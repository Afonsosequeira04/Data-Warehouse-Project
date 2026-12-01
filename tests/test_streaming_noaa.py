"""Tests for the NOAA NDBC producer, using the real captured snapshot."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

import pytest

from ingestion.streaming.noaa_buoys import (
    NoaaBuoysProducer,
    NoaaPayloadError,
    NoaaRequestError,
    parse_snapshot,
)
from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter

FIXTURES = Path(__file__).parent / "fixtures" / "noaa_ocean_buoys"
STATIONS = ("15009", "22101")


def snapshot() -> str:
    return (FIXTURES / "latest_obs_2stations.txt").read_text(encoding="iso-8859-1")


class FakeResponse:
    def __init__(self, text: str, status_code: int = 200) -> None:
        self.content = text.encode("iso-8859-1")
        self.status_code = status_code


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = list(responses)
        self.calls = 0

    def get(self, url: str, timeout: Any = None) -> FakeResponse:
        self.calls += 1
        return self.responses.pop(0)


def producer(
    responses: list[FakeResponse], *, stations: tuple[str, ...] = STATIONS
) -> Any:
    publisher = InMemoryPublisher()
    rejections = InMemoryRejectionWriter()
    session = FakeSession(responses)
    instance = NoaaBuoysProducer(
        publisher,
        rejections,
        producer_id="producer-test",
        station_ids=stations,
        interval_seconds=300,
        session=session,  # type: ignore[arg-type]
    )
    return instance, publisher, rejections, session


def payload_of(envelope_payload: str) -> dict[str, Any]:
    return json.loads(envelope_payload)


def with_wave_height(text: str, station: str, value: str) -> str:
    lines = []
    for line in text.splitlines():
        parts = line.split()
        if parts and parts[0] == station:
            parts[11] = value
            lines.append(" ".join(parts))
        else:
            lines.append(line)
    return "\n".join(lines)


def test_snapshot_yields_one_record_per_watched_station() -> None:
    parsed = parse_snapshot(
        snapshot(),
        producer_id="producer-test",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=STATIONS,
    )

    assert len(parsed.records) == 2
    assert parsed.seen_stations == frozenset(STATIONS)
    assert all(record.rejection is None for record in parsed.records)


def test_missing_measurement_becomes_null_and_never_zero() -> None:
    parsed = parse_snapshot(
        snapshot(),
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=("15009",),
    )

    envelope = parsed.records[0].envelope
    assert envelope is not None
    payload = payload_of(envelope.payload)
    assert payload["wave_height_m"] is None
    assert payload["gust_ms"] is None
    assert payload["tide_ft"] is None
    assert payload["pressure_hpa"] == pytest.approx(1017.3)
    assert payload["station"] == "15009"
    assert payload["timestamp"] == "2026-11-12T09:00:00Z"


def test_row_with_one_missing_measurement_is_not_dropped() -> None:
    parsed = parse_snapshot(
        snapshot(),
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=("22101",),
    )

    envelope = parsed.records[0].envelope
    assert envelope is not None
    payload = payload_of(envelope.payload)
    assert payload["pressure_hpa"] is None
    assert payload["wave_height_m"] == pytest.approx(0.5)


def test_raw_line_is_preserved_verbatim() -> None:
    text = snapshot()
    expected = next(line for line in text.splitlines() if line.split()[0] == "15009")

    parsed = parse_snapshot(
        text,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=("15009",),
    )

    envelope = parsed.records[0].envelope
    assert envelope is not None
    assert payload_of(envelope.payload)["raw_line"] == expected


def test_unwatched_station_is_skipped() -> None:
    parsed = parse_snapshot(
        snapshot(),
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=("15009",),
    )

    assert len(parsed.records) == 1
    assert parsed.seen_stations == frozenset({"15009"})


def test_header_without_a_required_column_is_refused() -> None:
    text = snapshot().replace(" WVHT", " WVHX")

    with pytest.raises(NoaaPayloadError, match="missing column"):
        parse_snapshot(
            text,
            producer_id="p",
            ingested_at="2026-11-28T14:00:00Z",
            allowed_stations=STATIONS,
        )


def test_snapshot_without_header_is_refused() -> None:
    with pytest.raises(NoaaPayloadError, match="no header"):
        parse_snapshot(
            "15009 0.000 -3.051\n",
            producer_id="p",
            ingested_at="2026-11-28T14:00:00Z",
            allowed_stations=STATIONS,
        )


def test_short_row_is_rejected() -> None:
    text = snapshot() + "\n15009 0.000 -3.051\n"

    parsed = parse_snapshot(
        text,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=STATIONS,
    )

    rejection = next(record.rejection for record in parsed.records if record.rejection)
    assert rejection.reason == "bad_value_shape"
    assert "expected 22" in rejection.detail


def test_non_numeric_value_is_rejected() -> None:
    text = snapshot().replace("1017.3", "1017,3")

    parsed = parse_snapshot(
        text,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=STATIONS,
    )

    rejection = next(record.rejection for record in parsed.records if record.rejection)
    assert rejection.reason == "bad_value_shape"
    assert "PRES" in rejection.detail


def test_invalid_timestamp_is_rejected() -> None:
    text = snapshot().replace("2026 11 12 09 00 209", "2026 13 12 09 00 209")

    parsed = parse_snapshot(
        text,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_stations=STATIONS,
    )

    rejection = next(record.rejection for record in parsed.records if record.rejection)
    assert rejection.reason == "missing_timestamp"


def test_second_poll_publishes_nothing_when_nothing_changed() -> None:
    text = snapshot()
    instance, publisher, _, _ = producer([FakeResponse(text), FakeResponse(text)])

    first = instance.poll_once()
    second = instance.poll_once()

    assert first == 2
    assert second == 0
    assert len(publisher.records) == 2


def test_a_row_rewritten_in_place_is_published_again() -> None:
    original = snapshot()
    rewritten = with_wave_height(original, "15009", "2.2")
    instance, publisher, _, _ = producer(
        [FakeResponse(original), FakeResponse(rewritten)]
    )

    instance.poll_once()
    published = instance.poll_once()

    assert published == 1
    record = publisher.records[-1]
    assert record.record_key == "15009:2026-11-12T09:00:00Z"
    assert payload_of(record.payload)["wave_height_m"] == pytest.approx(2.2)
    assert record.message_id != publisher.records[0].message_id


def test_absent_configured_station_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    instance, _, _, _ = producer(
        [FakeResponse(snapshot())], stations=("15009", "41009")
    )

    with caplog.at_level(logging.WARNING):
        instance.poll_once()

    assert "configured station(s) absent from the snapshot: 41009" in caplog.text


def test_http_error_raises_and_carries_the_status() -> None:
    instance, publisher, _, _ = producer([FakeResponse("", status_code=503)])

    with pytest.raises(NoaaRequestError) as excinfo:
        instance.poll_once()

    assert excinfo.value.status_code == 503
    assert publisher.records == []


def test_run_forever_does_not_fetch_when_already_stopped() -> None:
    instance, _, _, session = producer([FakeResponse(snapshot())])
    stop = threading.Event()
    stop.set()

    instance.run_forever(stop)

    assert session.calls == 0


def test_empty_station_list_is_refused() -> None:
    with pytest.raises(ValueError, match="station_ids"):
        NoaaBuoysProducer(
            InMemoryPublisher(),
            InMemoryRejectionWriter(),
            producer_id="p",
            station_ids=(),
            interval_seconds=300,
        )
