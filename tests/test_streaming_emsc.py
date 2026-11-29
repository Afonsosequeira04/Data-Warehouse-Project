"""Tests for the EMSC WebSocket producer, using the real captured frames."""

from __future__ import annotations

import asyncio
import json
import logging
import threading
from pathlib import Path
from typing import Any

import pytest

from ingestion.streaming import emsc
from ingestion.streaming.emsc import EmscProducer, parse_frame
from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter

FIXTURES = Path(__file__).parent / "fixtures" / "emsc_earthquakes"
FRAMES = (
    "ws_create_20261112_0000111.json",
    "ws_update_20261102_0000194.json",
    "ws_revision_20261112_0000085_a.json",
    "ws_revision_20261112_0000085_b.json",
)


def frame(name: str) -> str:
    return (FIXTURES / name).read_text(encoding="utf-8")


def producer() -> tuple[EmscProducer, InMemoryPublisher, InMemoryRejectionWriter]:
    publisher = InMemoryPublisher()
    rejections = InMemoryRejectionWriter()
    return (
        EmscProducer(publisher, rejections, producer_id="producer-test"),
        publisher,
        rejections,
    )


def test_create_frame_becomes_an_envelope() -> None:
    raw = frame("ws_create_20261112_0000111.json")

    parsed = parse_frame(
        raw, producer_id="producer-test", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.rejection is None
    envelope = parsed.envelope
    assert envelope is not None
    assert envelope.source == "emsc_earthquakes"
    assert envelope.record_key == "20261112_0000111:2026-11-12T09:49:23.583454Z"
    assert envelope.source_timestamp == "2026-11-12T09:49:23.583454Z"
    assert envelope.payload == raw
    assert envelope.payload_format == "json"
    assert envelope.ingested_at == "2026-11-28T14:00:00Z"


def test_revision_of_the_same_event_is_a_new_message() -> None:
    first = parse_frame(
        frame("ws_revision_20261112_0000085_a.json"),
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
    )
    second = parse_frame(
        frame("ws_revision_20261112_0000085_b.json"),
        producer_id="p",
        ingested_at="2026-11-28T14:00:05Z",
    )

    assert first.envelope is not None and second.envelope is not None
    assert first.envelope.record_key != second.envelope.record_key
    assert first.envelope.message_id != second.envelope.message_id
    assert first.envelope.record_key.startswith("20261112_0000085:")
    assert second.envelope.record_key.startswith("20261112_0000085:")


def test_every_frame_is_published_without_filtering() -> None:
    emsc_producer, publisher, rejections = producer()

    for name in FRAMES:
        emsc_producer.handle_frame(frame(name))

    assert len(publisher.records) == len(FRAMES)
    assert rejections.records == []
    assert emsc_producer.published == len(FRAMES)


def test_invalid_json_goes_to_quarantine() -> None:
    emsc_producer, publisher, rejections = producer()

    result = emsc_producer.handle_frame("this is not json")

    assert result is None
    assert publisher.records == []
    assert len(rejections.records) == 1
    rejection = rejections.records[0]
    assert rejection.reason == "unparsable"
    assert rejection.raw_payload == "this is not json"
    assert rejection.source == "emsc_earthquakes"


def test_frame_without_unid_goes_to_quarantine() -> None:
    payload = json.loads(frame("ws_create_20261112_0000111.json"))
    del payload["data"]["properties"]["unid"]

    parsed = parse_frame(
        json.dumps(payload), producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.envelope is None
    assert parsed.rejection is not None
    assert parsed.rejection.reason == "missing_identity"


def test_frame_without_lastupdate_goes_to_quarantine() -> None:
    payload = json.loads(frame("ws_create_20261112_0000111.json"))
    del payload["data"]["properties"]["lastupdate"]

    parsed = parse_frame(
        json.dumps(payload), producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.rejection is not None
    assert parsed.rejection.reason == "missing_timestamp"


def test_frame_with_unparsable_lastupdate_goes_to_quarantine() -> None:
    payload = json.loads(frame("ws_create_20261112_0000111.json"))
    payload["data"]["properties"]["lastupdate"] = "12/11/2026 09:49"

    parsed = parse_frame(
        json.dumps(payload), producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.rejection is not None
    assert parsed.rejection.reason == "missing_timestamp"


def test_unknown_action_goes_to_quarantine() -> None:
    payload = json.loads(frame("ws_create_20261112_0000111.json"))
    payload["action"] = "delete"

    parsed = parse_frame(
        json.dumps(payload), producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.rejection is not None
    assert parsed.rejection.reason == "bad_value_shape"


def test_frame_without_properties_goes_to_quarantine() -> None:
    payload = json.loads(frame("ws_create_20261112_0000111.json"))
    payload["data"] = {"type": "Feature"}

    parsed = parse_frame(
        json.dumps(payload), producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert parsed.rejection is not None
    assert parsed.rejection.reason == "missing_identity"


class FakeConnection:
    """Minimal stand-in for a websockets client connection."""

    def __init__(self, messages: list[str], error: Exception | None = None) -> None:
        self.messages = messages
        self.error = error
        self.closed = False

    def __aiter__(self) -> Any:
        return self._iterate()

    async def _iterate(self) -> Any:
        for message in self.messages:
            yield message
        if self.error is not None:
            raise self.error

    async def close(self) -> None:
        self.closed = True


def test_session_publishes_every_message() -> None:
    emsc_producer, publisher, _ = producer()
    connection = FakeConnection([frame(FRAMES[0]), frame(FRAMES[1])])

    asyncio.run(emsc_producer._session(connection, threading.Event()))

    assert [record.payload for record in publisher.records] == [
        frame(FRAMES[0]),
        frame(FRAMES[1]),
    ]


def test_session_stops_without_publishing_when_a_stop_is_pending() -> None:
    emsc_producer, publisher, _ = producer()
    stop = threading.Event()
    stop.set()
    connection = FakeConnection([frame(FRAMES[0])])

    asyncio.run(emsc_producer._session(connection, stop))

    assert publisher.records == []
    assert connection.closed is True


def test_session_propagates_a_dropped_connection() -> None:
    emsc_producer, _, _ = producer()
    connection = FakeConnection([], error=ConnectionResetError("socket closed"))

    with pytest.raises(ConnectionResetError):
        asyncio.run(emsc_producer._session(connection, threading.Event()))


def test_reconnect_loop_backs_off_and_stops(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    emsc_producer, _, _ = producer()
    stop = threading.Event()
    attempts: list[int] = []

    def failing_connect(*_args: object, **_kwargs: object) -> Any:
        attempts.append(1)
        raise ConnectionRefusedError("no route to host")

    async def stop_after_the_backoff(
        _self: object, stop_event: threading.Event, _seconds: float
    ) -> bool:
        stop_event.set()
        return True

    monkeypatch.setattr(emsc.websockets, "connect", failing_connect)
    monkeypatch.setattr(EmscProducer, "_sleep_unless_stopped", stop_after_the_backoff)

    with caplog.at_level(logging.INFO):
        asyncio.run(emsc_producer._run(stop))

    assert attempts == [1]
    assert "EMSC connection failed" in caplog.text
    assert "EMSC producer stopped" in caplog.text
