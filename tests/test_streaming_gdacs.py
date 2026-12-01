"""Tests for the GDACS producer, using the real captured RSS body."""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

import pytest

from ingestion.streaming.gdacs import (
    GdacsPayloadError,
    GdacsProducer,
    GdacsRequestError,
    parse_feed,
    parse_item,
)
from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter

FIXTURES = Path(__file__).parent / "fixtures" / "gdacs_disaster_alerts"
ITEM_KEYS = {"EQ:1577901:1747213", "EQ:1577696:1746999", "TC:1001351:6"}


def feed() -> str:
    return (FIXTURES / "rss_3items.xml").read_text(encoding="utf-8-sig")


class FakeResponse:
    def __init__(
        self,
        content: str = "",
        status_code: int = 200,
        headers: dict[str, str] | None = None,
    ) -> None:
        self.content = content.encode("utf-8")
        self.status_code = status_code
        self.headers = headers or {}


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, headers: Any = None, timeout: Any = None) -> FakeResponse:
        self.calls.append({"url": url, "headers": headers or {}, "timeout": timeout})
        return self.responses.pop(0)


def producer(responses: list[FakeResponse]) -> Any:
    publisher = InMemoryPublisher()
    rejections = InMemoryRejectionWriter()
    session = FakeSession(responses)
    instance = GdacsProducer(
        publisher,
        rejections,
        producer_id="producer-test",
        interval_seconds=300,
        session=session,  # type: ignore[arg-type]
    )
    return instance, publisher, rejections, session


def test_feed_yields_one_envelope_per_item() -> None:
    parsed = parse_feed(
        feed(), producer_id="producer-test", ingested_at="2026-11-28T14:00:00Z"
    )

    keys = {
        item.record.envelope.record_key
        for item in parsed.records
        if item.record.envelope
    }
    assert keys == ITEM_KEYS
    assert all(item.record.rejection is None for item in parsed.records)


def test_item_payload_is_the_exact_source_xml() -> None:
    text = feed()

    parsed = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    for item in parsed.records:
        envelope = item.record.envelope
        assert envelope is not None
        assert envelope.payload.startswith("<item>")
        assert envelope.payload.endswith("</item>")
        assert envelope.payload in text
        assert envelope.payload_format == "xml"


def test_source_timestamp_is_normalised_to_utc() -> None:
    text = feed()

    parsed = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    timestamps = {
        item.record.envelope.record_key: item.record.envelope.source_timestamp
        for item in parsed.records
        if item.record.envelope
    }
    assert timestamps["EQ:1577901:1747213"] == "2026-11-18T02:42:22Z"
    assert timestamps["TC:1001351:6"] == "2026-11-18T01:51:24Z"


def test_item_that_is_no_longer_current_is_still_published() -> None:
    text = feed().replace(
        "<gdacs:iscurrent>true</gdacs:iscurrent>",
        "<gdacs:iscurrent>false</gdacs:iscurrent>",
    )

    parsed = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    assert len(parsed.records) == 3
    assert all(item.record.envelope is not None for item in parsed.records)


def test_item_order_does_not_change_the_identity() -> None:
    text = feed()
    items = re.findall(r"<item>.*?</item>", text, re.DOTALL)
    reversed_text = text
    for original, replacement in zip(items, reversed(items), strict=True):
        reversed_text = reversed_text.replace(original, replacement, 1)

    first = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")
    second = parse_feed(
        reversed_text, producer_id="p", ingested_at="2026-11-28T14:00:00Z"
    )

    assert {
        i.record.envelope.record_key for i in first.records if i.record.envelope
    } == {i.record.envelope.record_key for i in second.records if i.record.envelope}


def test_cold_start_publishes_every_item_then_nothing_changes() -> None:
    text = feed()
    instance, publisher, _, _ = producer(
        [
            FakeResponse(
                text,
                headers={
                    "ETag": '"abc"',
                    "Last-Modified": "Wed, 18 Nov 2026 02:45:54 GMT",
                },
            ),
            FakeResponse(text),
        ]
    )

    first = instance.poll_once()
    second = instance.poll_once()

    assert first == 3
    assert second == 0
    assert len(publisher.records) == 3


def test_reordered_feed_publishes_nothing_new() -> None:
    text = feed()
    items = re.findall(r"<item>.*?</item>", text, re.DOTALL)
    reversed_text = text
    for original, replacement in zip(items, reversed(items), strict=True):
        reversed_text = reversed_text.replace(original, replacement, 1)
    instance, publisher, _, _ = producer(
        [FakeResponse(text), FakeResponse(reversed_text)]
    )

    instance.poll_once()
    published = instance.poll_once()

    assert published == 0
    assert len(publisher.records) == 3


def test_version_change_republishes_the_episode() -> None:
    original = feed()
    bumped = original.replace(
        "<gdacs:version>1</gdacs:version>", "<gdacs:version>2</gdacs:version>", 1
    )
    instance, publisher, _, _ = producer([FakeResponse(original), FakeResponse(bumped)])

    instance.poll_once()
    published = instance.poll_once()

    assert published == 1
    assert publisher.records[-1].record_key == "EQ:1577901:1747213"
    assert publisher.records[-1].message_id != publisher.records[0].message_id


def test_item_without_event_id_is_rejected() -> None:
    text = feed().replace("<gdacs:eventid>1577901</gdacs:eventid>", "")

    parsed = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    rejection = next(
        item.record.rejection for item in parsed.records if item.record.rejection
    )
    assert rejection.reason == "missing_identity"


def test_item_without_datemodified_is_rejected() -> None:
    text = feed().replace(
        "<gdacs:datemodified>Wed, 18 Nov 2026 02:42:22 GMT</gdacs:datemodified>", ""
    )

    parsed = parse_feed(text, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    rejection = next(
        item.record.rejection for item in parsed.records if item.record.rejection
    )
    assert rejection.reason == "missing_timestamp"


def test_malformed_item_is_rejected_and_the_rest_is_published() -> None:
    text = feed()
    first_item = re.findall(r"<item>.*?</item>", text, re.DOTALL)[0]
    broken = text.replace(first_item, "<item><unclosed></item>", 1)

    parsed = parse_feed(broken, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    assert len(parsed.records) == 3
    assert sum(1 for item in parsed.records if item.record.rejection) == 1
    assert sum(1 for item in parsed.records if item.record.envelope) == 2


def test_body_without_rss_is_refused() -> None:
    with pytest.raises(GdacsPayloadError, match="RSS"):
        parse_feed(
            "not xml at all", producer_id="p", ingested_at="2026-11-28T14:00:00Z"
        )


def test_not_modified_response_publishes_nothing() -> None:
    instance, publisher, _, session = producer([FakeResponse(status_code=304)])

    published = instance.poll_once()

    assert published == 0
    assert publisher.records == []
    assert session.calls[0]["headers"] == {}


def test_conditional_headers_are_sent_after_a_successful_poll() -> None:
    text = feed()
    instance, _, _, session = producer(
        [
            FakeResponse(
                text,
                headers={
                    "ETag": '"abc"',
                    "Last-Modified": "Wed, 18 Nov 2026 02:45:54 GMT",
                },
            ),
            FakeResponse(status_code=304),
        ]
    )

    instance.poll_once()
    instance.poll_once()

    assert session.calls[0]["headers"] == {}
    assert session.calls[1]["headers"] == {
        "If-None-Match": '"abc"',
        "If-Modified-Since": "Wed, 18 Nov 2026 02:45:54 GMT",
    }


def test_cache_validators_are_not_stored_when_the_body_fails() -> None:
    instance, _, _, session = producer(
        [
            FakeResponse("not xml", headers={"ETag": '"bad"'}),
            FakeResponse(feed()),
        ]
    )

    with pytest.raises(GdacsPayloadError):
        instance.poll_once()
    instance.poll_once()

    assert instance._etag is None
    assert session.calls[1]["headers"] == {}


def test_http_error_raises_and_carries_the_status() -> None:
    instance, publisher, _, _ = producer([FakeResponse(status_code=500)])

    with pytest.raises(GdacsRequestError) as excinfo:
        instance.poll_once()

    assert excinfo.value.status_code == 500
    assert publisher.records == []


def test_run_forever_does_not_fetch_when_already_stopped() -> None:
    instance, _, _, session = producer([FakeResponse(feed())])
    stop = threading.Event()
    stop.set()

    instance.run_forever(stop)

    assert session.calls == []


def test_parse_item_is_exposed_for_single_item_tests() -> None:
    raw = re.findall(r"<item>.*?</item>", feed(), re.DOTALL)[0]

    parsed = parse_item(raw, producer_id="p", ingested_at="2026-11-28T14:00:00Z")

    assert parsed.record.envelope is not None
    assert parsed.fingerprint is not None
