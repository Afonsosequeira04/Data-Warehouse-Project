"""Tests for the shared envelope, rejection record and in-memory publishers."""

from __future__ import annotations

import json

import pytest

from ingestion.streaming.envelope import (
    Envelope,
    RejectionRecord,
    content_hash,
    rfc822_to_utc_iso,
    to_utc_iso,
    utc_now_iso,
)
from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter


def make_envelope(**overrides: object) -> Envelope:
    values: dict[str, object] = {
        "source": "gdacs",
        "message_id": "gdacs:EQ:1577901:1:abc123",
        "record_key": "EQ:1577901:1",
        "source_timestamp": "2026-11-18T02:42:22Z",
        "producer_id": "producer-test",
        "ingested_at": "2026-11-18T02:50:00Z",
        "payload_format": "xml",
        "payload": "<item><title>Green earthquake</title></item>",
    }
    values.update(overrides)
    return Envelope(**values)  # type: ignore[arg-type]


def test_envelope_round_trips_through_json() -> None:
    envelope = make_envelope()

    restored = json.loads(envelope.to_json())

    assert restored["envelope_version"] == 1
    assert restored["source"] == "gdacs"
    assert restored["payload"] == envelope.payload
    assert restored["payload_format"] == "xml"


def test_envelope_rejects_unknown_payload_format() -> None:
    with pytest.raises(ValueError, match="payload_format"):
        make_envelope(payload_format="csv")


def test_envelope_rejects_empty_payload() -> None:
    with pytest.raises(ValueError, match="payload"):
        make_envelope(payload="")


def test_envelope_rejects_unsupported_version() -> None:
    with pytest.raises(ValueError, match="envelope_version"):
        make_envelope(envelope_version=2)


def test_envelope_allows_missing_source_timestamp() -> None:
    envelope = make_envelope(source_timestamp=None)

    assert envelope.as_dict()["source_timestamp"] is None


def test_rejection_record_accepts_known_reason() -> None:
    record = RejectionRecord(
        source="usgs_water_gauges",
        producer_id="producer-test",
        rejected_at="2026-11-28T14:00:00Z",
        reason="missing_identity",
        detail="feature without monitoring_location_id",
        raw_payload='{"type": "Feature"}',
    )

    assert record.as_dict()["reason"] == "missing_identity"


def test_rejection_record_rejects_unknown_reason() -> None:
    with pytest.raises(ValueError, match="reason"):
        RejectionRecord(
            source="gdacs",
            producer_id="producer-test",
            rejected_at="2026-11-28T14:00:00Z",
            reason="not_a_reason",
            detail="detail",
            raw_payload="",
        )


def test_content_hash_is_stable_and_order_sensitive() -> None:
    assert content_hash("a", "b") == content_hash("a", "b")
    assert content_hash("a", "b") != content_hash("b", "a")


def test_to_utc_iso_preserves_sub_second_precision() -> None:
    assert to_utc_iso("2026-11-12T09:49:23.583454Z") == "2026-11-12T09:49:23.583454Z"
    assert to_utc_iso("2026-11-12T10:49:23+01:00") == "2026-11-12T09:49:23Z"


def test_to_utc_iso_rejects_naive_timestamp() -> None:
    with pytest.raises(ValueError, match="timezone"):
        to_utc_iso("2026-11-12T09:49:23")


def test_rfc822_to_utc_iso() -> None:
    assert rfc822_to_utc_iso("Wed, 18 Nov 2026 02:42:22 GMT") == "2026-11-18T02:42:22Z"


def test_utc_now_iso_ends_with_z() -> None:
    assert utc_now_iso().endswith("Z")


def test_in_memory_publisher_keeps_order_and_groups_by_source() -> None:
    publisher = InMemoryPublisher()
    first = make_envelope()
    second = make_envelope(
        source="noaa_ocean_buoys", payload_format="json", payload="{}"
    )

    publisher.publish([first, second])
    publisher.close()

    assert publisher.records == [first, second]
    assert publisher.by_source()["gdacs"] == [first]
    assert publisher.closed is True


def test_in_memory_publisher_refuses_to_publish_after_close() -> None:
    publisher = InMemoryPublisher()
    publisher.close()

    with pytest.raises(RuntimeError, match="closed"):
        publisher.publish([make_envelope()])


def test_in_memory_rejection_writer_keeps_records() -> None:
    writer = InMemoryRejectionWriter()
    record = RejectionRecord(
        source="gdacs",
        producer_id="producer-test",
        rejected_at="2026-11-28T14:00:00Z",
        reason="unparsable",
        detail="not XML",
        raw_payload="<item",
    )

    writer.write([record])

    assert writer.records == [record]
