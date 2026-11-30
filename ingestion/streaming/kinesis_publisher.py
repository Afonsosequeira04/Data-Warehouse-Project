"""Kinesis publication for the always-on producers.

The producers hand over complete envelopes and this module owns everything
Kinesis-specific: the newline-terminated JSON line, the record batching, the
partition key and the partial-failure retry.

One design choice is deliberate: :meth:`KinesisPublisher.publish` is
synchronous. A slow or throttled stream therefore blocks the producer thread
that is publishing instead of filling an in-memory queue, which is the bounded
queueing the plan asks for: memory cannot grow with the backlog, because there
is no backlog. At the volume of these four sources (a few hundred bytes per
record, a handful of records per poll) the blocking time is negligible.

Every record ends with a newline. Firehose concatenates records into one object
without adding separators, so the producer-side newline is what makes the
delivered object valid JSON Lines.

``boto3`` is imported lazily so importing this module costs nothing and the unit
tests never need credentials.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable, Sequence
from typing import Any

from ingestion.streaming.envelope import Envelope

logger = logging.getLogger(__name__)

# Kinesis API limits: 500 records and 10 MiB per PutRecords call. The publisher
# stays well under the byte ceiling so a single large record never fails the
# whole batch.
MAX_RECORDS_PER_PUT = 500
MAX_BYTES_PER_PUT = 5 * 1024 * 1024
MAX_RECORD_BYTES = 1024 * 1024
MAX_ATTEMPTS = 5
BASE_BACKOFF_SECONDS = 0.2
MAX_BACKOFF_SECONDS = 5.0
RETRYABLE_ERROR_CODES = frozenset(
    {
        "ProvisionedThroughputExceededException",
        "LimitExceededException",
        "InternalFailure",
        "ServiceUnavailableException",
    }
)


class KinesisPublishError(RuntimeError):
    """A batch could not be published within the bounded retries."""


def encode_record(envelope: Envelope) -> bytes:
    """Return one newline-terminated JSON line for Kinesis."""
    return (envelope.to_json() + "\n").encode("utf-8")


class KinesisPublisher:
    """Publish envelopes to one Kinesis stream, retrying partial failures."""

    def __init__(
        self,
        stream_name: str,
        *,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        if not stream_name:
            raise ValueError("stream_name must not be empty")
        self.stream_name = stream_name
        self._client = client
        self._sleep = sleep

    @property
    def client(self) -> Any:
        if self._client is None:
            import boto3  # imported lazily: no boto3 at import time

            self._client = boto3.client("kinesis")
        return self._client

    def publish(self, records: Sequence[Envelope]) -> None:
        """Publish ``records``, in order, in as few calls as the limits allow."""
        if not records:
            return
        batch: list[dict[str, Any]] = []
        size = 0
        for envelope in records:
            data = encode_record(envelope)
            if len(data) > MAX_RECORD_BYTES:
                raise ValueError(
                    f"record {envelope.message_id!r} is {len(data)} bytes, "
                    f"over the {MAX_RECORD_BYTES} byte limit"
                )
            if batch and size + len(data) > MAX_BYTES_PER_PUT:
                self._put(batch)
                batch, size = [], 0
            batch.append({"Data": data, "PartitionKey": envelope.source})
            size += len(data)
            if len(batch) == MAX_RECORDS_PER_PUT:
                self._put(batch)
                batch, size = [], 0
        if batch:
            self._put(batch)

    def _put(self, batch: list[dict[str, Any]]) -> None:
        """Put ``batch``, retrying only the records Kinesis rejected."""
        pending = batch
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                response = self.client.put_records(
                    StreamName=self.stream_name, Records=pending
                )
            except Exception as exc:
                if not _is_retryable(exc) or attempt == MAX_ATTEMPTS:
                    raise KinesisPublishError(
                        f"PutRecords to {self.stream_name!r} failed on attempt "
                        f"{attempt}: {exc}"
                    ) from exc
                self._backoff(attempt, reason=str(exc))
                continue

            failed = response.get("FailedRecordCount", 0) or 0
            if not failed:
                logger.debug("published %d record(s)", len(pending))
                return

            results = response.get("Records", [])
            retry: list[dict[str, Any]] = []
            last_error = ""
            for position, result in enumerate(results):
                if "ErrorCode" not in result:
                    continue
                last_error = f"{result.get('ErrorCode')}: {result.get('ErrorMessage')}"
                retry.append(pending[position])
            if not retry:
                # The response claimed failures but named none: treat it as a
                # rejected batch rather than silently dropping records.
                raise KinesisPublishError(
                    f"PutRecords reported {failed} failure(s) without an "
                    "ErrorCode; refusing to drop records"
                )
            logger.warning(
                "%d of %d record(s) rejected by Kinesis (%s), retrying",
                len(retry),
                len(pending),
                last_error,
            )
            pending = retry
            if attempt == MAX_ATTEMPTS:
                break
            self._backoff(attempt, reason=last_error)

        raise KinesisPublishError(
            f"{len(pending)} record(s) still rejected after {MAX_ATTEMPTS} attempts"
        )

    def _backoff(self, attempt: int, *, reason: str) -> None:
        delay = min(BASE_BACKOFF_SECONDS * 2 ** (attempt - 1), MAX_BACKOFF_SECONDS)
        logger.warning("Kinesis put failed (%s), retrying in %.1f s", reason, delay)
        self._sleep(delay)

    def close(self) -> None:
        """Release the client. Nothing is buffered, so there is nothing to flush."""
        self._client = None


def _is_retryable(exc: Exception) -> bool:
    """Return True for throttling and transient service errors."""
    code = getattr(exc, "response", {}).get("Error", {}).get("Code")
    if code in RETRYABLE_ERROR_CODES:
        return True
    return type(exc).__name__ in {"EndpointConnectionError", "ConnectionError"}
