"""Tests for the Kinesis publication boundary."""

from __future__ import annotations

import json

import pytest

from ingestion.streaming.envelope import Envelope
from ingestion.streaming.kinesis_publisher import (
    MAX_ATTEMPTS,
    KinesisPublisher,
    KinesisPublishError,
    encode_record,
)


def _envelope(
    index: int = 0, *, source: str = "emsc_earthquakes", size: int = 10
) -> Envelope:
    return Envelope(
        source=source,
        message_id=f"{source}:{index}",
        record_key=str(index),
        source_timestamp="2026-11-30T10:00:00Z",
        producer_id="test",
        ingested_at="2026-11-30T10:00:01Z",
        payload_format="json",
        payload="x" * size,
    )


class FakeClient:
    """Records every PutRecords call and replays scripted responses."""

    def __init__(self, responses: list[object] | None = None) -> None:
        self.calls: list[list[dict]] = []
        self._responses = list(responses or [])

    def put_records(self, *, StreamName: str, Records: list[dict]) -> dict:
        self.calls.append(list(Records))
        if self._responses:
            response = self._responses.pop(0)
            if isinstance(response, Exception):
                raise response
            return response  # type: ignore[return-value]
        return {
            "FailedRecordCount": 0,
            "Records": [
                {"SequenceNumber": str(i), "ShardId": "shardId-000000000000"}
                for i in range(len(Records))
            ],
        }


def _throttled() -> Exception:
    class ClientError(Exception):
        def __init__(self) -> None:
            super().__init__("rate exceeded")
            self.response = {
                "Error": {"Code": "ProvisionedThroughputExceededException"}
            }

    return ClientError()


def test_a_record_is_one_newline_terminated_json_line() -> None:
    envelope = _envelope()

    data = encode_record(envelope)

    assert data.endswith(b"\n")
    assert b"\n" not in data[:-1]
    assert json.loads(data) == envelope.as_dict()


def test_records_are_batched_under_the_putrecords_limit() -> None:
    client = FakeClient()
    publisher = KinesisPublisher("stream", client=client)

    publisher.publish([_envelope(i) for i in range(501)])

    assert [len(call) for call in client.calls] == [500, 1]
    assert all(
        record["PartitionKey"] == "emsc_earthquakes"
        for call in client.calls
        for record in call
    )
    assert all(
        record["Data"].endswith(b"\n") for call in client.calls for record in call
    )


def test_a_partial_failure_retries_only_the_rejected_records() -> None:
    client = FakeClient(
        [
            {
                "FailedRecordCount": 1,
                "Records": [
                    {"SequenceNumber": "1", "ShardId": "s"},
                    {
                        "ErrorCode": "ProvisionedThroughputExceededException",
                        "ErrorMessage": "slow down",
                    },
                ],
            }
        ]
    )
    sleeps: list[float] = []
    publisher = KinesisPublisher("stream", client=client, sleep=sleeps.append)

    publisher.publish([_envelope(0), _envelope(1)])

    assert [len(call) for call in client.calls] == [2, 1]
    assert client.calls[1][0]["PartitionKey"] == "emsc_earthquakes"
    assert json.loads(client.calls[1][0]["Data"])["message_id"] == "emsc_earthquakes:1"
    assert sleeps == [0.2]


def test_a_throttled_call_is_retried() -> None:
    client = FakeClient([_throttled()])
    sleeps: list[float] = []
    publisher = KinesisPublisher("stream", client=client, sleep=sleeps.append)

    publisher.publish([_envelope()])

    assert len(client.calls) == 2
    assert sleeps == [0.2]


def test_a_non_retryable_error_fails_immediately() -> None:
    class AccessDenied(Exception):
        def __init__(self) -> None:
            super().__init__("denied")
            self.response = {"Error": {"Code": "AccessDeniedException"}}

    client = FakeClient([AccessDenied()])
    publisher = KinesisPublisher("stream", client=client, sleep=lambda _: None)

    with pytest.raises(KinesisPublishError) as excinfo:
        publisher.publish([_envelope()])

    assert "attempt 1" in str(excinfo.value)
    assert len(client.calls) == 1


def test_records_are_never_dropped_after_the_retries_run_out() -> None:
    failing = {
        "FailedRecordCount": 1,
        "Records": [
            {
                "ErrorCode": "ProvisionedThroughputExceededException",
                "ErrorMessage": "no",
            }
        ],
    }
    client = FakeClient([failing] * MAX_ATTEMPTS)
    publisher = KinesisPublisher("stream", client=client, sleep=lambda _: None)

    with pytest.raises(KinesisPublishError) as excinfo:
        publisher.publish([_envelope()])

    assert f"after {MAX_ATTEMPTS} attempts" in str(excinfo.value)
    assert len(client.calls) == MAX_ATTEMPTS


def test_a_reported_failure_without_an_error_code_is_not_silently_dropped() -> None:
    client = FakeClient(
        [{"FailedRecordCount": 1, "Records": [{"SequenceNumber": "1"}]}]
    )
    publisher = KinesisPublisher("stream", client=client, sleep=lambda _: None)

    with pytest.raises(KinesisPublishError) as excinfo:
        publisher.publish([_envelope()])

    assert "refusing to drop records" in str(excinfo.value)


def test_an_empty_batch_is_a_no_op() -> None:
    client = FakeClient()
    publisher = KinesisPublisher("stream", client=client)

    publisher.publish([])

    assert client.calls == []


def test_an_oversized_record_is_rejected_before_the_call() -> None:
    client = FakeClient()
    publisher = KinesisPublisher("stream", client=client)

    with pytest.raises(ValueError, match="over the 1048576 byte limit"):
        publisher.publish([_envelope(size=1024 * 1024)])

    assert client.calls == []


def test_the_client_is_created_lazily() -> None:
    publisher = KinesisPublisher("stream", client=FakeClient())

    assert publisher.stream_name == "stream"
    assert publisher.client is not None
