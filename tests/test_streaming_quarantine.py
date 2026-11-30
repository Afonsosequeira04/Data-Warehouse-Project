"""Tests for the S3 quarantine writer."""

from __future__ import annotations

import json
from datetime import UTC, datetime

from ingestion.streaming.envelope import RejectionRecord
from ingestion.streaming.quarantine import S3QuarantineWriter


def _rejection(source: str, reason: str = "unparsable") -> RejectionRecord:
    return RejectionRecord(
        source=source,
        producer_id="test",
        rejected_at="2026-11-30T10:00:00Z",
        reason=reason,
        detail="payload is not valid JSON",
        raw_payload="{not json",
    )


class FakeS3:
    def __init__(self) -> None:
        self.objects: list[dict] = []

    def put_object(self, **kwargs: object) -> dict:
        self.objects.append(kwargs)
        return {"ETag": '"abc"'}


def test_records_are_grouped_per_source_and_day() -> None:
    client = FakeS3()
    writer = S3QuarantineWriter(
        "landing-bucket",
        client=client,
        clock=lambda: datetime(2026, 11, 30, 10, 15, tzinfo=UTC),
    )

    writer.write(
        [
            _rejection("emsc_earthquakes"),
            _rejection("emsc_earthquakes", reason="missing_identity"),
            _rejection("gdacs_disaster_alerts"),
        ]
    )

    assert len(client.objects) == 2
    keys = sorted(obj["Key"] for obj in client.objects)
    assert keys[0].startswith(
        "quarantine/stream/emsc_earthquakes/ingest_date=2026-11-30/"
    )
    assert keys[1].startswith(
        "quarantine/stream/gdacs_disaster_alerts/ingest_date=2026-11-30/"
    )
    assert all(key.endswith(".ndjson") for key in keys)
    assert all(obj["Bucket"] == "landing-bucket" for obj in client.objects)


def test_the_body_is_one_json_object_per_line() -> None:
    client = FakeS3()
    writer = S3QuarantineWriter("bucket", client=client)

    writer.write([_rejection("emsc_earthquakes"), _rejection("emsc_earthquakes")])

    body = client.objects[0]["Body"].decode("utf-8")
    lines = body.split("\n")
    assert len(lines) == 2
    assert [json.loads(line)["reason"] for line in lines] == [
        "unparsable",
        "unparsable",
    ]
    assert client.objects[0]["Metadata"] == {
        "source": "emsc_earthquakes",
        "record_count": "2",
    }
    assert client.objects[0]["ContentType"] == "application/x-ndjson"


def test_an_empty_batch_writes_nothing() -> None:
    client = FakeS3()
    writer = S3QuarantineWriter("bucket", client=client)

    writer.write([])

    assert client.objects == []


def test_the_key_is_unique_per_write() -> None:
    client = FakeS3()
    writer = S3QuarantineWriter("bucket", client=client)

    writer.write([_rejection("emsc_earthquakes")])
    writer.write([_rejection("emsc_earthquakes")])

    assert client.objects[0]["Key"] != client.objects[1]["Key"]
