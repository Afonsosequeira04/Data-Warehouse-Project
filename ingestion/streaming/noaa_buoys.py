"""NOAA NDBC buoy producer.

Source contract (verified in the P4c spike, see
``tests/fixtures/noaa_ocean_buoys/README.md``):

- ``latest_obs.txt`` is a full snapshot of every reporting station, two ``#``
  header lines (names, then units) and rows that split safely on whitespace;
- every row carries its own ``YYYY MM DD hh mm`` and stations mix 10-minute and
  hourly cadences in the same file;
- a missing measurement is the literal ``MM``; it becomes ``null`` and is never
  zero, and a row is never dropped because one measurement is missing;
- the snapshot is about 30 minutes behind ``realtime2`` and can rewrite a row
  in place (the same ``(station, timestamp)`` first with ``MM``, later with a
  value), so a change is detected on the parsed content, not only on the key.

The payload is a JSON object with the parsed fields and the untouched line in
``raw_line``, so the source text survives without pushing whitespace-formatted
text downstream.
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

import requests

from ingestion.core.http import build_session
from ingestion.streaming.envelope import (
    Envelope,
    ParsedRecord,
    RejectionRecord,
    content_hash,
    utc_now_iso,
)
from ingestion.streaming.publisher import Publisher, RejectionWriter
from ingestion.streaming.runtime import run_polling

logger = logging.getLogger(__name__)

SOURCE = "noaa_ocean_buoys"
DEFAULT_URL = "https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt"
REQUEST_TIMEOUT_SECONDS = 30
MISSING = "MM"

# Column name in the header -> field name in the payload.
NUMERIC_COLUMNS = (
    ("LAT", "latitude"),
    ("LON", "longitude"),
    ("WDIR", "wind_direction_deg"),
    ("WSPD", "wind_speed_ms"),
    ("GST", "gust_ms"),
    ("WVHT", "wave_height_m"),
    ("DPD", "dominant_wave_period_s"),
    ("APD", "average_wave_period_s"),
    ("MWD", "mean_wave_direction_deg"),
    ("PRES", "pressure_hpa"),
    ("PTDY", "pressure_tendency_hpa"),
    ("ATMP", "air_temperature_c"),
    ("WTMP", "water_temperature_c"),
    ("DEWP", "dewpoint_c"),
    ("VIS", "visibility_nmi"),
    ("TIDE", "tide_ft"),
)
REQUIRED_COLUMNS = ("STN", "YYYY", "MM", "DD", "hh", "mm") + tuple(
    column for column, _ in NUMERIC_COLUMNS
)


class NoaaError(RuntimeError):
    """Base class for NOAA producer failures."""


class NoaaRequestError(NoaaError):
    """The HTTP request failed or returned a non-200 status."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class NoaaPayloadError(NoaaError):
    """The snapshot does not match the documented fixed-width shape."""


class NoaaValueError(NoaaError):
    """A field is neither a number nor ``MM``."""

    def __init__(self, column: str, value: str) -> None:
        super().__init__(f"column {column} has value {value!r}")
        self.column = column
        self.value = value


@dataclass(frozen=True, slots=True)
class SnapshotParse:
    """The publishable and rejected rows of one snapshot."""

    records: tuple[ParsedRecord, ...]
    seen_stations: frozenset[str]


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


def parse_header(text: str) -> list[str]:
    """Return the column names from the first ``#`` header line."""
    for line in text.splitlines():
        if line.startswith("#"):
            columns = line.lstrip("#").split()
            missing = [column for column in REQUIRED_COLUMNS if column not in columns]
            if missing:
                raise NoaaPayloadError(
                    f"header is missing column(s): {', '.join(missing)}"
                )
            return columns
    raise NoaaPayloadError("snapshot has no header line")


def _number(value: str, column: str) -> float | None:
    if value == MISSING:
        return None
    try:
        return float(value)
    except ValueError as exc:
        raise NoaaValueError(column, value) from exc


def _timestamp(row: dict[str, str]) -> str:
    moment = datetime(
        int(row["YYYY"]),
        int(row["MM"]),
        int(row["DD"]),
        int(row["hh"]),
        int(row["mm"]),
        tzinfo=UTC,
    )
    return moment.isoformat().replace("+00:00", "Z")


def parse_snapshot(
    text: str,
    *,
    producer_id: str,
    ingested_at: str,
    allowed_stations: Sequence[str],
) -> SnapshotParse:
    """Turn a snapshot into envelopes for the watched stations."""
    columns = parse_header(text)
    index = {column: position for position, column in enumerate(columns)}
    allowed = set(allowed_stations)

    records: list[ParsedRecord] = []
    seen: set[str] = set()

    for line in text.splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        parts = line.split()
        if len(parts) < len(columns):
            records.append(
                _rejection(
                    "bad_value_shape",
                    f"row has {len(parts)} field(s), expected {len(columns)}",
                    line,
                    producer_id,
                    ingested_at,
                )
            )
            continue
        row = {column: parts[position] for column, position in index.items()}
        station = row["STN"]
        if station not in allowed:
            continue
        seen.add(station)

        try:
            fields: dict[str, Any] = {
                field: _number(row[column], column) for column, field in NUMERIC_COLUMNS
            }
        except NoaaValueError as exc:
            records.append(
                _rejection("bad_value_shape", str(exc), line, producer_id, ingested_at)
            )
            continue

        try:
            timestamp = _timestamp(row)
        except ValueError as exc:
            records.append(
                _rejection(
                    "missing_timestamp",
                    f"row timestamp: {exc}",
                    line,
                    producer_id,
                    ingested_at,
                )
            )
            continue

        payload = json.dumps(
            {"station": station, "timestamp": timestamp, **fields, "raw_line": line},
            ensure_ascii=False,
            separators=(",", ":"),
            sort_keys=True,
        )
        record_key = f"{station}:{timestamp}"
        records.append(
            ParsedRecord(
                envelope=Envelope(
                    source=SOURCE,
                    message_id=f"{SOURCE}:{record_key}:{content_hash(payload)[:12]}",
                    record_key=record_key,
                    source_timestamp=timestamp,
                    producer_id=producer_id,
                    ingested_at=ingested_at,
                    payload_format="json",
                    payload=payload,
                )
            )
        )

    return SnapshotParse(records=tuple(records), seen_stations=frozenset(seen))


class NoaaBuoysProducer:
    """Polls the NDBC snapshot and publishes the watched stations' changes."""

    def __init__(
        self,
        publisher: Publisher,
        rejection_writer: RejectionWriter,
        *,
        producer_id: str,
        station_ids: Sequence[str],
        interval_seconds: int,
        url: str = DEFAULT_URL,
        session: requests.Session | None = None,
    ) -> None:
        if not station_ids:
            raise ValueError("station_ids must not be empty")
        self.publisher = publisher
        self.rejection_writer = rejection_writer
        self.producer_id = producer_id
        self.station_ids = tuple(station_ids)
        self.interval_seconds = interval_seconds
        self.url = url
        self._session = session or build_session()
        self._state: dict[str, str] = {}
        self.published = 0
        self.rejected = 0

    def _fetch(self) -> str:
        response = self._session.get(self.url, timeout=REQUEST_TIMEOUT_SECONDS)
        if response.status_code != 200:
            raise NoaaRequestError(
                f"HTTP {response.status_code} from {self.url}",
                status_code=response.status_code,
            )
        return response.content.decode("iso-8859-1")

    def poll_once(self) -> int:
        """Fetch once, publish what changed, and return the number published."""
        text = self._fetch()
        parsed = parse_snapshot(
            text,
            producer_id=self.producer_id,
            ingested_at=utc_now_iso(),
            allowed_stations=self.station_ids,
        )

        published: list[Envelope] = []
        rejections: list[RejectionRecord] = []
        state: dict[str, str] = {}
        for record in parsed.records:
            if record.rejection is not None:
                rejections.append(record.rejection)
                continue
            envelope = record.envelope
            assert envelope is not None
            fingerprint = content_hash(envelope.payload)
            state[envelope.record_key] = fingerprint
            if self._state.get(envelope.record_key) != fingerprint:
                published.append(envelope)

        missing = [
            station
            for station in self.station_ids
            if station not in parsed.seen_stations
        ]
        if missing:
            logger.warning(
                "configured station(s) absent from the snapshot: %s", ", ".join(missing)
            )

        if rejections:
            self.rejection_writer.write(rejections)
            self.rejected += len(rejections)
        if published:
            self.publisher.publish(published)
            self.published += len(published)

        self._state = state
        logger.info(
            "NOAA poll: %d watched row(s), %d published, %d rejected",
            len(state),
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
