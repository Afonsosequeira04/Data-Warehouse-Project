"""USGS Water Data gauge producer.

Source contract (verified in the P4c spike, see
``tests/fixtures/usgs_water_gauges/README.md``):

- one request to ``latest-continuous`` returns the newest value per series for
  the whole watch list, so the poll is one HTTP call whatever the list size;
- ``value`` is a string, or null with a ``qualifier`` list (``["DRY"]``,
  ``["LESSTHAN"]``); a null is published as null and never coerced to zero;
- ``time`` is the observation time and ``last_modified`` is when the row was
  written, so the newest value can be hours old and freshness is a per-site
  question, not a global one;
- a configured site that returns nothing is logged, not silently dropped.

The producer keeps the newest value per series reachable even when a site
publishes hours late, which a fixed lookback window cannot do. The documented
cost is that values published during an outage are lost: recovering them is a
backfill, not the always-on loop.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import requests

from ingestion.core.http import build_session
from ingestion.streaming.envelope import (
    Envelope,
    ParsedRecord,
    RejectionRecord,
    content_hash,
    to_utc_iso,
    utc_now_iso,
)
from ingestion.streaming.publisher import Publisher, RejectionWriter
from ingestion.streaming.runtime import run_polling

logger = logging.getLogger(__name__)

SOURCE = "usgs_water_gauges"
DEFAULT_URL = (
    "https://api.waterdata.usgs.gov/ogcapi/v1/collections/latest-continuous/items"
)
REQUEST_TIMEOUT_SECONDS = 30
MAX_FEATURES = 200


class UsgsError(RuntimeError):
    """Base class for USGS producer failures."""


class UsgsRequestError(UsgsError):
    """The HTTP request failed or returned a non-200 status."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class UsgsPayloadError(UsgsError):
    """The response body does not match the documented GeoJSON shape."""


@dataclass(frozen=True, slots=True)
class FeatureParse:
    """A parsed feature, its site, and the fingerprint of its content."""

    record: ParsedRecord
    site_id: str | None = None
    fingerprint: str | None = None


def _rejection(
    reason: str, detail: str, raw: str, producer_id: str, rejected_at: str
) -> ParsedRecord:
    return ParsedRecord(
        rejection=RejectionRecord(
            source=SOURCE,
            producer_id=producer_id,
            rejected_at=rejected_at,
            reason=reason,
            detail=detail,
            raw_payload=raw,
        )
    )


def parse_feature(
    feature: Any,
    *,
    producer_id: str,
    ingested_at: str,
    allowed_sites: Mapping[str, Any] | Sequence[str],
) -> FeatureParse:
    """Turn one GeoJSON feature into an envelope, a rejection, or nothing."""
    raw = json.dumps(feature, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if not isinstance(feature, dict):
        return FeatureParse(
            _rejection(
                "unparsable", "feature is not an object", raw, producer_id, ingested_at
            )
        )

    properties = feature.get("properties")
    if not isinstance(properties, dict):
        return FeatureParse(
            _rejection(
                "bad_value_shape",
                "'properties' is not an object",
                raw,
                producer_id,
                ingested_at,
            )
        )

    site_id = properties.get("monitoring_location_id")
    parameter = properties.get("parameter_code")
    time = properties.get("time")
    if not isinstance(site_id, str) or not site_id:
        return FeatureParse(
            _rejection(
                "missing_identity",
                "monitoring_location_id is missing",
                raw,
                producer_id,
                ingested_at,
            )
        )
    if not isinstance(parameter, str) or not parameter:
        return FeatureParse(
            _rejection(
                "missing_identity",
                "parameter_code is missing",
                raw,
                producer_id,
                ingested_at,
            )
        )
    if not isinstance(time, str) or not time:
        return FeatureParse(
            _rejection(
                "missing_identity", "time is missing", raw, producer_id, ingested_at
            )
        )

    if site_id not in allowed_sites:
        return FeatureParse(
            _rejection(
                "unknown_station",
                f"{site_id} is not in the configured watch list",
                raw,
                producer_id,
                ingested_at,
            ),
            site_id=site_id,
        )

    try:
        source_timestamp = to_utc_iso(time)
    except ValueError as exc:
        return FeatureParse(
            _rejection(
                "missing_timestamp", f"time: {exc}", raw, producer_id, ingested_at
            ),
            site_id=site_id,
        )

    value = properties.get("value")
    if value is not None and not isinstance(value, str):
        return FeatureParse(
            _rejection(
                "bad_value_shape",
                f"value is {type(value).__name__}, expected a string or null",
                raw,
                producer_id,
                ingested_at,
            ),
            site_id=site_id,
        )

    qualifier = properties.get("qualifier")
    fingerprint = content_hash(
        value or "",
        json.dumps(qualifier, sort_keys=True, ensure_ascii=False),
        str(properties.get("unit_of_measure") or ""),
        str(properties.get("approval_status") or ""),
    )
    record_key = f"{site_id}:{parameter}:{source_timestamp}"
    envelope = Envelope(
        source=SOURCE,
        message_id=f"{SOURCE}:{record_key}:{fingerprint[:12]}",
        record_key=record_key,
        source_timestamp=source_timestamp,
        producer_id=producer_id,
        ingested_at=ingested_at,
        payload_format="json",
        payload=raw,
    )
    return FeatureParse(
        ParsedRecord(envelope=envelope), site_id=site_id, fingerprint=fingerprint
    )


class UsgsWaterProducer:
    """Polls the newest value per watched series and publishes the changes."""

    def __init__(
        self,
        publisher: Publisher,
        rejection_writer: RejectionWriter,
        *,
        producer_id: str,
        station_ids: Sequence[str],
        parameters: Sequence[str],
        interval_seconds: int,
        url: str = DEFAULT_URL,
        session: requests.Session | None = None,
    ) -> None:
        if not station_ids:
            raise ValueError("station_ids must not be empty")
        if not parameters:
            raise ValueError("parameters must not be empty")
        self.publisher = publisher
        self.rejection_writer = rejection_writer
        self.producer_id = producer_id
        self.station_ids = tuple(station_ids)
        self.parameters = tuple(parameters)
        self.interval_seconds = interval_seconds
        self.url = url
        self._session = session or build_session()
        self._state: dict[str, str] = {}
        self.published = 0
        self.rejected = 0

    def _fetch(self) -> dict[str, Any]:
        params = {
            "monitoring_location_id": ",".join(self.station_ids),
            "parameter_code": ",".join(self.parameters),
            "limit": str(MAX_FEATURES),
        }
        response = self._session.get(
            self.url, params=params, timeout=REQUEST_TIMEOUT_SECONDS
        )
        if response.status_code != 200:
            raise UsgsRequestError(
                f"HTTP {response.status_code} from {self.url}",
                status_code=response.status_code,
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise UsgsPayloadError(f"response is not JSON: {exc}") from exc
        if not isinstance(payload, dict):
            raise UsgsPayloadError("response is not a JSON object")
        return payload

    def poll_once(self) -> int:
        """Fetch once, publish what changed, and return the number published."""
        payload = self._fetch()
        features = payload.get("features")
        if not isinstance(features, list):
            raise UsgsPayloadError("response has no 'features' list")

        ingested_at = utc_now_iso()
        published: list[Envelope] = []
        rejections: list[RejectionRecord] = []
        state: dict[str, str] = {}
        seen_sites: set[str] = set()

        for feature in features:
            parsed = parse_feature(
                feature,
                producer_id=self.producer_id,
                ingested_at=ingested_at,
                allowed_sites=self.station_ids,
            )
            if parsed.site_id is not None:
                seen_sites.add(parsed.site_id)
            if parsed.record.rejection is not None:
                rejections.append(parsed.record.rejection)
                continue
            envelope = parsed.record.envelope
            assert envelope is not None and parsed.fingerprint is not None
            state[envelope.record_key] = parsed.fingerprint
            if self._state.get(envelope.record_key) != parsed.fingerprint:
                published.append(envelope)

        missing = [site for site in self.station_ids if site not in seen_sites]
        if missing:
            logger.warning(
                "no observation returned for %d configured site(s): %s",
                len(missing),
                ", ".join(missing),
            )

        if rejections:
            self.rejection_writer.write(rejections)
            self.rejected += len(rejections)
        if published:
            self.publisher.publish(published)
            self.published += len(published)

        self._state = state
        logger.info(
            "USGS poll: %d feature(s), %d published, %d rejected",
            len(features),
            len(published),
            len(rejections),
        )
        return len(published)

    def run_forever(
        self,
        stop_event: threading.Event,
        *,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        """Poll every ``interval_seconds`` until ``stop_event`` is set."""
        run_polling(
            self.poll_once, self.interval_seconds, stop_event, on_cycle=on_cycle
        )
