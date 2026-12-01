"""GDACS disaster alert producer.

Source contract (verified in the P4c spike, see
``tests/fixtures/gdacs_disaster_alerts/README.md``):

- RSS 2.0 feed with ``gdacs``, ``dc``, ``geo``, ``glide`` and ``georss``
  namespaces; one ``<item>`` per event episode;
- the identity of an episode is ``(eventtype, eventid, episodeid)`` and its
  state is ``(version, datemodified)``;
- the feed is rebuilt every few minutes whether or not anything changed, and
  the build timestamps move on every rebuild, so neither ``pubDate`` nor the
  maximum ``datemodified`` is a change signal;
- item order is not meaningful, ``dateadded`` does not move when an episode is
  updated, and ``iscurrent=false`` items are still published;
- conditional GET works: a rebuild that changed nothing answers 304.

The producer publishes an episode when its key is new or when ``version``,
``datemodified`` or the item itself changed. A cold start publishes every item
currently in the feed; the duplicates of a restart are bounded by the feed size
and Silver deduplicates them.
"""

from __future__ import annotations

import logging
import re
import threading
import xml.etree.ElementTree as ET
from collections.abc import Callable
from dataclasses import dataclass

import requests

from ingestion.core.http import build_session
from ingestion.streaming.envelope import (
    Envelope,
    ParsedRecord,
    RejectionRecord,
    content_hash,
    rfc822_to_utc_iso,
    utc_now_iso,
)
from ingestion.streaming.publisher import Publisher, RejectionWriter
from ingestion.streaming.runtime import run_polling

logger = logging.getLogger(__name__)

SOURCE = "gdacs_disaster_alerts"
DEFAULT_URL = "https://www.gdacs.org/xml/rss.xml"
REQUEST_TIMEOUT_SECONDS = 45
GDACS_NS = {"gdacs": "http://www.gdacs.org"}

_ITEM_PATTERN = re.compile(r"<item>.*?</item>", re.DOTALL)
_NAMESPACE_ROOT = (
    '<rss version="2.0" '
    'xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:geo="http://www.w3.org/2003/01/geo/wgs84_pos#" '
    'xmlns:gdacs="http://www.gdacs.org" '
    'xmlns:glide="http://glidenumber.net" '
    'xmlns:georss="http://www.georss.org/georss">'
)


class GdacsError(RuntimeError):
    """Base class for GDACS producer failures."""


class GdacsRequestError(GdacsError):
    """The HTTP request failed or returned an unexpected status."""

    def __init__(self, message: str, *, status_code: int) -> None:
        super().__init__(message)
        self.status_code = status_code


class GdacsPayloadError(GdacsError):
    """The body is not the RSS document the producer expects."""


@dataclass(frozen=True, slots=True)
class ItemParse:
    """A parsed item and, when it is publishable, its change fingerprint."""

    record: ParsedRecord
    fingerprint: str | None = None


@dataclass(frozen=True, slots=True)
class FeedParse:
    """The publishable and rejected items of one feed body."""

    records: tuple[ItemParse, ...]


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


def _field(item: ET.Element, name: str) -> str:
    return (item.findtext(f"gdacs:{name}", namespaces=GDACS_NS) or "").strip()


def parse_item(raw: str, *, producer_id: str, ingested_at: str) -> ItemParse:
    """Turn one raw ``<item>`` into an envelope or a rejection."""
    try:
        item = ET.fromstring(_NAMESPACE_ROOT + raw + "</rss>")[0]
    except ET.ParseError as exc:
        return ItemParse(
            _rejection(
                "unparsable", f"item is not XML: {exc}", raw, producer_id, ingested_at
            )
        )

    event_type = _field(item, "eventtype")
    event_id = _field(item, "eventid")
    episode_id = _field(item, "episodeid")
    if not event_type or not event_id or not episode_id:
        return ItemParse(
            _rejection(
                "missing_identity",
                f"eventtype={event_type!r} eventid={event_id!r} episodeid={episode_id!r}",
                raw,
                producer_id,
                ingested_at,
            )
        )

    datemodified = _field(item, "datemodified")
    if not datemodified:
        return ItemParse(
            _rejection(
                "missing_timestamp",
                "gdacs:datemodified is missing",
                raw,
                producer_id,
                ingested_at,
            )
        )
    try:
        source_timestamp = rfc822_to_utc_iso(datemodified)
    except (TypeError, ValueError) as exc:
        return ItemParse(
            _rejection(
                "missing_timestamp",
                f"datemodified: {exc}",
                raw,
                producer_id,
                ingested_at,
            )
        )

    version = _field(item, "version")
    fingerprint = content_hash(version, datemodified, raw)
    record_key = f"{event_type}:{event_id}:{episode_id}"
    return ItemParse(
        ParsedRecord(
            envelope=Envelope(
                source=SOURCE,
                message_id=f"{SOURCE}:{record_key}:{fingerprint[:12]}",
                record_key=record_key,
                source_timestamp=source_timestamp,
                producer_id=producer_id,
                ingested_at=ingested_at,
                payload_format="xml",
                payload=raw,
            )
        ),
        fingerprint=fingerprint,
    )


def parse_feed(text: str, *, producer_id: str, ingested_at: str) -> FeedParse:
    """Turn an RSS body into envelopes, one per item."""
    if "<rss" not in text:
        raise GdacsPayloadError("body is not an RSS document")
    items = _ITEM_PATTERN.findall(text)
    records = tuple(
        parse_item(raw, producer_id=producer_id, ingested_at=ingested_at)
        for raw in items
    )
    return FeedParse(records=records)


class GdacsProducer:
    """Polls the GDACS feed with conditional GET and publishes the changes."""

    def __init__(
        self,
        publisher: Publisher,
        rejection_writer: RejectionWriter,
        *,
        producer_id: str,
        interval_seconds: int,
        url: str = DEFAULT_URL,
        session: requests.Session | None = None,
    ) -> None:
        self.publisher = publisher
        self.rejection_writer = rejection_writer
        self.producer_id = producer_id
        self.interval_seconds = interval_seconds
        self.url = url
        self._session = session or build_session()
        self._state: dict[str, str] = {}
        self._etag: str | None = None
        self._last_modified: str | None = None
        self.published = 0
        self.rejected = 0

    def _fetch(self) -> tuple[str, str | None, str | None] | None:
        headers = {}
        if self._etag:
            headers["If-None-Match"] = self._etag
        if self._last_modified:
            headers["If-Modified-Since"] = self._last_modified

        response = self._session.get(
            self.url, headers=headers, timeout=REQUEST_TIMEOUT_SECONDS
        )
        if response.status_code == 304:
            return None
        if response.status_code != 200:
            raise GdacsRequestError(
                f"HTTP {response.status_code} from {self.url}",
                status_code=response.status_code,
            )
        text = response.content.decode("utf-8-sig")
        return text, response.headers.get("ETag"), response.headers.get("Last-Modified")

    def poll_once(self) -> int:
        """Fetch once, publish what changed, and return the number published."""
        fetched = self._fetch()
        if fetched is None:
            logger.info("GDACS feed unchanged (HTTP 304)")
            return 0
        text, etag, last_modified = fetched

        parsed = parse_feed(
            text, producer_id=self.producer_id, ingested_at=utc_now_iso()
        )

        published: list[Envelope] = []
        rejections: list[RejectionRecord] = []
        state: dict[str, str] = {}
        for parsed_item in parsed.records:
            record = parsed_item.record
            if record.rejection is not None:
                rejections.append(record.rejection)
                continue
            envelope = record.envelope
            assert envelope is not None and parsed_item.fingerprint is not None
            state[envelope.record_key] = parsed_item.fingerprint
            if self._state.get(envelope.record_key) != parsed_item.fingerprint:
                published.append(envelope)

        if rejections:
            self.rejection_writer.write(rejections)
            self.rejected += len(rejections)
        if published:
            self.publisher.publish(published)
            self.published += len(published)

        # Only remember the cache validators once the body was actually
        # processed, so a failed poll cannot turn the next one into a 304.
        self._state = state
        self._etag = etag
        self._last_modified = last_modified

        logger.info(
            "GDACS poll: %d item(s), %d published, %d rejected",
            len(parsed.records),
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
