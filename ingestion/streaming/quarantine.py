"""S3 quarantine for records a producer refused.

Every rejected record keeps enough context to diagnose it: the source, the
producer identity, the rejection time, a machine-readable reason, a detail
string and the raw payload exactly as it arrived. The objects are grouped per
source and per UTC day and written as NDJSON, so one file answers "which
records were rejected by this source today, and why".

    s3://<bucket>/quarantine/stream/<source>/ingest_date=YYYY-MM-DD/<ts>-<id>.ndjson

This mirrors the batch path's quarantine boundary (ADR-002): the ingestion
layer keeps the record and the reason, it never coerces a bad payload into a
plausible one.

``boto3`` is imported lazily so the module imports without credentials.
"""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any

from ingestion.streaming.envelope import RejectionRecord

logger = logging.getLogger(__name__)


class S3QuarantineWriter:
    """Write rejected records to one S3 prefix per source and day."""

    def __init__(
        self,
        bucket: str,
        *,
        prefix: str = "quarantine/stream",
        client: Any | None = None,
        clock: Any = None,
    ) -> None:
        if not bucket:
            raise ValueError("bucket must not be empty")
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        self._client = client
        self._clock = clock or (lambda: datetime.now(UTC))

    @property
    def client(self) -> Any:
        if self._client is None:
            import boto3  # imported lazily: no boto3 at import time

            self._client = boto3.client("s3")
        return self._client

    def key_for(self, source: str, *, at: datetime) -> str:
        """Return the object key for one source at one instant."""
        identifier = uuid.uuid4().hex[:12]
        return "/".join(
            [
                self.prefix,
                source,
                f"ingest_date={at:%Y-%m-%d}",
                f"{at:%Y%m%dT%H%M%SZ}-{identifier}.ndjson",
            ]
        )

    def write(self, records: Sequence[RejectionRecord]) -> None:
        """Write ``records`` grouped by source; an empty batch is a no-op."""
        if not records:
            return
        grouped: dict[str, list[RejectionRecord]] = {}
        for record in records:
            grouped.setdefault(record.source, []).append(record)

        now = self._clock()
        for source, group in grouped.items():
            body = "\n".join(
                json.dumps(record.as_dict(), ensure_ascii=False) for record in group
            )
            key = self.key_for(source, at=now)
            self.client.put_object(
                Bucket=self.bucket,
                Key=key,
                Body=body.encode("utf-8"),
                ContentType="application/x-ndjson",
                Metadata={
                    "source": source,
                    "record_count": str(len(group)),
                },
            )
            logger.warning(
                "wrote %d rejected record(s) for %s to s3://%s/%s",
                len(group),
                source,
                self.bucket,
                key,
            )
