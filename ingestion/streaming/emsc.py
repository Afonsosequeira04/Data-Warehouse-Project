"""EMSC earthquake producer over the real-time WebSocket.

Source contract (verified in the P4c spike, see
``tests/fixtures/emsc_earthquakes/README.md``):

- one JSON text frame per event change, with top-level ``action`` and ``data``,
  where ``data`` is a GeoJSON ``Feature``;
- ``action`` is ``create`` or ``update``;
- the identity of a frame is ``(unid, lastupdate)``: a revised event arrives
  again with the same ``unid`` and a newer ``lastupdate``, so a revision is a
  new message, not a replacement;
- the server sends no backlog and no heartbeat, so a reconnection starts from
  the next event and the FDSN endpoint is the only way to fill a gap;
- every frame is published, with no filter on magnitude, region or alert level.

The socket is held open and reconnected with exponential backoff. Nothing here
interprets an event: the frame is published byte-exact and Silver decides.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from collections.abc import Callable

import websockets

from ingestion.streaming.envelope import (
    Envelope,
    ParsedRecord,
    RejectionRecord,
    to_utc_iso,
    utc_now_iso,
)
from ingestion.streaming.publisher import Publisher, RejectionWriter
from ingestion.streaming.runtime import (
    MAX_BACKOFF_SECONDS,
    MIN_BACKOFF_SECONDS,
    notify_cycle,
)

logger = logging.getLogger(__name__)

SOURCE = "emsc_earthquakes"
DEFAULT_URL = "wss://www.seismicportal.eu/standing_order/websocket"
ACTIONS = frozenset({"create", "update"})
CONNECT_TIMEOUT_SECONDS = 30
PING_INTERVAL_SECONDS = 20
# Liveness tick while the socket is open and no frame arrives. Well under the
# health check's silence window, so a quiet source never looks dead.
HEALTH_TICK_SECONDS = 60
PING_TIMEOUT_SECONDS = 20
STOP_POLL_SECONDS = 0.5


def _rejection(
    reason: str, detail: str, raw: str, producer_id: str, rejected_at: str
) -> RejectionRecord:
    return RejectionRecord(
        source=SOURCE,
        producer_id=producer_id,
        rejected_at=rejected_at,
        reason=reason,
        detail=detail,
        raw_payload=raw,
    )


def parse_frame(
    raw: str, *, producer_id: str, ingested_at: str | None = None
) -> ParsedRecord:
    """Turn one WebSocket frame into an envelope or a rejection."""
    at = ingested_at or utc_now_iso()

    try:
        frame = json.loads(raw)
    except json.JSONDecodeError as exc:
        return ParsedRecord(
            rejection=_rejection(
                "unparsable",
                f"frame is not JSON: {exc.msg} at offset {exc.pos}",
                raw,
                producer_id,
                at,
            )
        )
    if not isinstance(frame, dict):
        return ParsedRecord(
            rejection=_rejection(
                "unparsable", "frame is not a JSON object", raw, producer_id, at
            )
        )

    action = frame.get("action")
    if action not in ACTIONS:
        return ParsedRecord(
            rejection=_rejection(
                "bad_value_shape", f"unknown action {action!r}", raw, producer_id, at
            )
        )

    data = frame.get("data")
    if not isinstance(data, dict):
        return ParsedRecord(
            rejection=_rejection(
                "missing_identity", "'data' is not an object", raw, producer_id, at
            )
        )

    properties = data.get("properties")
    if not isinstance(properties, dict):
        return ParsedRecord(
            rejection=_rejection(
                "missing_identity",
                "'data.properties' is not an object",
                raw,
                producer_id,
                at,
            )
        )

    unid = properties.get("unid")
    lastupdate = properties.get("lastupdate")
    if not isinstance(unid, str) or not unid.strip():
        return ParsedRecord(
            rejection=_rejection(
                "missing_identity", "properties.unid is missing", raw, producer_id, at
            )
        )
    if not isinstance(lastupdate, str) or not lastupdate.strip():
        return ParsedRecord(
            rejection=_rejection(
                "missing_timestamp",
                "properties.lastupdate is missing",
                raw,
                producer_id,
                at,
            )
        )

    try:
        source_timestamp = to_utc_iso(lastupdate)
    except ValueError as exc:
        return ParsedRecord(
            rejection=_rejection(
                "missing_timestamp", f"lastupdate: {exc}", raw, producer_id, at
            )
        )

    record_key = f"{unid}:{source_timestamp}"
    return ParsedRecord(
        envelope=Envelope(
            source=SOURCE,
            message_id=f"{SOURCE}:{record_key}",
            record_key=record_key,
            source_timestamp=source_timestamp,
            producer_id=producer_id,
            ingested_at=at,
            payload_format="json",
            payload=raw,
        )
    )


class EmscProducer:
    """Holds the EMSC WebSocket open and publishes every frame it receives."""

    def __init__(
        self,
        publisher: Publisher,
        rejection_writer: RejectionWriter,
        *,
        producer_id: str,
        url: str = DEFAULT_URL,
    ) -> None:
        self.publisher = publisher
        self.rejection_writer = rejection_writer
        self.producer_id = producer_id
        self.url = url
        self.published = 0
        self.rejected = 0

    def handle_frame(
        self, raw: str, *, ingested_at: str | None = None
    ) -> Envelope | None:
        """Publish one frame, or send it to quarantine."""
        parsed = parse_frame(raw, producer_id=self.producer_id, ingested_at=ingested_at)
        if parsed.rejection is not None:
            self.rejected += 1
            self.rejection_writer.write([parsed.rejection])
            logger.warning("rejected frame: %s", parsed.rejection.detail)
            return None
        assert parsed.envelope is not None  # guaranteed by ParsedRecord
        self.publisher.publish([parsed.envelope])
        self.published += 1
        return parsed.envelope

    def run_forever(
        self,
        stop_event: threading.Event,
        *,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        """Run the socket until ``stop_event`` is set."""
        asyncio.run(self._run(stop_event, on_cycle))

    async def _run(
        self,
        stop_event: threading.Event,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        delay = MIN_BACKOFF_SECONDS
        while not stop_event.is_set():
            try:
                async with websockets.connect(
                    self.url,
                    open_timeout=CONNECT_TIMEOUT_SECONDS,
                    ping_interval=PING_INTERVAL_SECONDS,
                    ping_timeout=PING_TIMEOUT_SECONDS,
                ) as connection:
                    logger.info("connected to %s", self.url)
                    delay = MIN_BACKOFF_SECONDS
                    notify_cycle(on_cycle, "connected")
                    await self._session(connection, stop_event, on_cycle)
            except asyncio.CancelledError:
                raise
            except Exception:
                if stop_event.is_set():
                    break
                logger.exception(
                    "EMSC connection failed, reconnecting in %.0f s", delay
                )

            if stop_event.is_set():
                break
            if await self._sleep_unless_stopped(stop_event, delay):
                break
            delay = min(delay * 2, MAX_BACKOFF_SECONDS)

        logger.info("EMSC producer stopped after %s message(s)", self.published)

    async def _session(
        self,
        connection: object,
        stop_event: threading.Event,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        """Consume frames until the socket ends or a stop is requested."""
        consumer = asyncio.create_task(self._consume(connection, stop_event, on_cycle))
        keepalive = asyncio.create_task(self._keepalive(stop_event, on_cycle))
        stopper = asyncio.create_task(self._stop_when_requested(connection, stop_event))
        done, pending = await asyncio.wait(
            {consumer, keepalive, stopper}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            task.result()

    async def _consume(
        self,
        connection: object,
        stop_event: threading.Event,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        async for message in connection:  # type: ignore[attr-defined]
            if stop_event.is_set():
                return
            if isinstance(message, bytes):
                message = message.decode("utf-8", errors="replace")
            self.handle_frame(message)
            notify_cycle(on_cycle, "frame")

    async def _keepalive(
        self,
        stop_event: threading.Event,
        on_cycle: Callable[[str], None] | None = None,
    ) -> None:
        """Mark a cycle while the socket stays open and no frame arrives.

        EMSC sends no heartbeat, so a quiet hour means no frames at all. The
        open socket is still doing its job, and this tick keeps that visible
        without asking the producer to publish anything.
        """
        while not stop_event.is_set():
            await asyncio.sleep(HEALTH_TICK_SECONDS)
            if stop_event.is_set():
                return
            notify_cycle(on_cycle, "socket open")

    async def _stop_when_requested(
        self, connection: object, stop_event: threading.Event
    ) -> None:
        while not stop_event.is_set():
            await asyncio.sleep(STOP_POLL_SECONDS)
        await connection.close()  # type: ignore[attr-defined]

    async def _sleep_unless_stopped(
        self, stop_event: threading.Event, seconds: float
    ) -> bool:
        """Sleep up to ``seconds``, returning True as soon as a stop is requested."""
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while not stop_event.is_set():
            remaining = deadline - loop.time()
            if remaining <= 0:
                return False
            await asyncio.sleep(min(STOP_POLL_SECONDS, remaining))
        return True
