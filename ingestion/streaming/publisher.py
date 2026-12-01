"""Publication boundary for the always-on producers.

Producers never talk to Kinesis, S3 or boto3 directly. They are handed a
``Publisher`` for accepted messages and a ``RejectionWriter`` for records they
refused, which keeps every source module testable without AWS and makes the
runtime swap (in-memory here, Kinesis and quarantine later) a one-line change
in the process entrypoint.

This module deliberately imports nothing from AWS.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from ingestion.streaming.envelope import Envelope, RejectionRecord


class Publisher(Protocol):
    """Where accepted envelopes go."""

    def publish(self, records: Sequence[Envelope]) -> None:
        """Publish a batch of envelopes; an empty batch is a no-op."""

    def close(self) -> None:
        """Release any resource held by the publisher."""


class RejectionWriter(Protocol):
    """Where rejected records go, for the quarantine path."""

    def write(self, records: Sequence[RejectionRecord]) -> None:
        """Write a batch of rejections; an empty batch is a no-op."""


class InMemoryPublisher:
    """Test and local publisher that keeps every envelope in a list."""

    def __init__(self) -> None:
        self.records: list[Envelope] = []
        self._closed = False

    def publish(self, records: Sequence[Envelope]) -> None:
        if self._closed:
            raise RuntimeError("publisher is closed")
        self.records.extend(records)

    def close(self) -> None:
        self._closed = True

    @property
    def closed(self) -> bool:
        return self._closed

    def by_source(self) -> dict[str, list[Envelope]]:
        """Group the published envelopes by source, in publication order."""
        grouped: dict[str, list[Envelope]] = {}
        for record in self.records:
            grouped.setdefault(record.source, []).append(record)
        return grouped


class InMemoryRejectionWriter:
    """Test and local rejection writer that keeps every record in a list."""

    def __init__(self) -> None:
        self.records: list[RejectionRecord] = []

    def write(self, records: Sequence[RejectionRecord]) -> None:
        self.records.extend(records)
