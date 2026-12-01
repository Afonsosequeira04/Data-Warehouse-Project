"""Message envelope and rejection record shared by the always-on producers.

Every source publishes the same shape so Bronze and the quarantine path can be
written once. The envelope carries the technical metadata the pipeline needs
(source, stable identity, source timestamp, ingestion time, producer) and the
source payload as text, exactly as received, with a format tag that tells
downstream how to parse it. A producer does the minimum normalisation needed to
build the identity and the timestamp; everything else stays in the payload.

The envelope is the unit that lands in Kinesis. ``record_key`` is what Silver
deduplicates on, and ``message_id`` is what makes a retry idempotent.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any

ENVELOPE_VERSION = 1
PAYLOAD_FORMATS = frozenset({"json", "xml"})
REJECTION_REASONS = frozenset(
    {
        "unparsable",
        "missing_identity",
        "missing_timestamp",
        "unknown_station",
        "bad_value_shape",
    }
)


def utc_now_iso() -> str:
    """Return the current UTC time as an ISO 8601 string with a ``Z`` suffix."""
    return datetime.now(UTC).isoformat().replace("+00:00", "Z")


def to_utc_iso(value: str) -> str:
    """Normalise an ISO 8601 timestamp to UTC with a ``Z`` suffix.

    Sub-second precision is preserved: EMSC revisions can differ only below the
    second, and the identity depends on it.
    """
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp has no timezone: {value!r}")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def rfc822_to_utc_iso(value: str) -> str:
    """Convert an RSS ``pubDate``-style timestamp to UTC ISO 8601."""
    parsed = parsedate_to_datetime(value)
    if parsed.tzinfo is None:
        raise ValueError(f"timestamp has no timezone: {value!r}")
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def content_hash(*parts: str) -> str:
    """Return a stable SHA-256 hash of the given parts, for change detection."""
    joined = "\x1f".join(parts)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def _require_text(value: str, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    if not value.strip():
        raise ValueError(f"{name} must be a non-empty string")
    return value


@dataclass(frozen=True, slots=True)
class Envelope:
    """One message as published by a producer."""

    source: str
    message_id: str
    record_key: str
    source_timestamp: str | None
    producer_id: str
    ingested_at: str
    payload_format: str
    payload: str
    envelope_version: int = ENVELOPE_VERSION

    def __post_init__(self) -> None:
        _require_text(self.source, "source")
        _require_text(self.message_id, "message_id")
        _require_text(self.record_key, "record_key")
        _require_text(self.producer_id, "producer_id")
        _require_text(self.ingested_at, "ingested_at")
        if self.source_timestamp is not None:
            _require_text(self.source_timestamp, "source_timestamp")
        if self.payload_format not in PAYLOAD_FORMATS:
            raise ValueError(
                f"payload_format must be one of {sorted(PAYLOAD_FORMATS)}, "
                f"got {self.payload_format!r}"
            )
        if not isinstance(self.payload, str) or not self.payload:
            raise ValueError("payload must be a non-empty string")
        if self.envelope_version != ENVELOPE_VERSION:
            raise ValueError(f"unsupported envelope_version {self.envelope_version}")

    def as_dict(self) -> dict[str, Any]:
        """Return the envelope as a JSON-serialisable dict."""
        return asdict(self)

    def to_json(self) -> str:
        """Serialise the envelope for the wire."""
        return json.dumps(
            self.as_dict(), ensure_ascii=False, separators=(",", ":"), sort_keys=True
        )


@dataclass(frozen=True, slots=True)
class RejectionRecord:
    """A record a producer refused to publish, kept for quarantine."""

    source: str
    producer_id: str
    rejected_at: str
    reason: str
    detail: str
    raw_payload: str

    def __post_init__(self) -> None:
        _require_text(self.source, "source")
        _require_text(self.producer_id, "producer_id")
        _require_text(self.rejected_at, "rejected_at")
        if self.reason not in REJECTION_REASONS:
            raise ValueError(
                f"reason must be one of {sorted(REJECTION_REASONS)}, got {self.reason!r}"
            )
        _require_text(self.detail, "detail")
        if not isinstance(self.raw_payload, str):
            raise TypeError("raw_payload must be a string")

    def as_dict(self) -> dict[str, Any]:
        """Return the rejection as a JSON-serialisable dict."""
        return asdict(self)


@dataclass(frozen=True, slots=True)
class ParsedRecord:
    """Either an envelope ready to publish or the rejection that replaced it.

    Parsing a source record has exactly two outcomes, and keeping them in one
    type makes the producers' loops free of ``try/except`` around validation
    while still guaranteeing that a rejected record keeps its raw payload.
    """

    envelope: Envelope | None = None
    rejection: RejectionRecord | None = None

    def __post_init__(self) -> None:
        if (self.envelope is None) == (self.rejection is None):
            raise ValueError("exactly one of envelope or rejection must be set")
