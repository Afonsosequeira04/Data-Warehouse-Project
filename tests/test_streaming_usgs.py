"""Tests for the USGS Water Data producer, using the real captured payloads."""

from __future__ import annotations

import copy
import json
import logging
import threading
from pathlib import Path
from typing import Any

import pytest

from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter
from ingestion.streaming.usgs_water import (
    UsgsPayloadError,
    UsgsRequestError,
    UsgsWaterProducer,
    parse_feature,
)

FIXTURES = Path(__file__).parent / "fixtures" / "usgs_water_gauges"
SITE = "USGS-01646500"


def load(name: str) -> dict[str, Any]:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


class FakeResponse:
    def __init__(self, payload: Any, status_code: int = 200) -> None:
        self.payload = payload
        self.status_code = status_code

    def json(self) -> Any:
        if isinstance(self.payload, Exception):
            raise self.payload
        return self.payload


class FakeSession:
    def __init__(self, responses: list[FakeResponse]) -> None:
        self.responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, params: Any = None, timeout: Any = None) -> FakeResponse:
        self.calls.append({"url": url, "params": params, "timeout": timeout})
        return self.responses.pop(0)


def producer(responses: list[FakeResponse], *, sites: tuple[str, ...] = (SITE,)) -> Any:
    publisher = InMemoryPublisher()
    rejections = InMemoryRejectionWriter()
    session = FakeSession(responses)
    instance = UsgsWaterProducer(
        publisher,
        rejections,
        producer_id="producer-test",
        station_ids=sites,
        parameters=("00060", "00065"),
        interval_seconds=300,
        session=session,  # type: ignore[arg-type]
    )
    return instance, publisher, rejections, session


def test_parse_feature_builds_an_envelope_with_the_string_value_intact() -> None:
    feature = load("latest_continuous_2series.json")["features"][0]

    parsed = parse_feature(
        feature,
        producer_id="producer-test",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=(SITE,),
    )

    envelope = parsed.record.envelope
    assert envelope is not None
    assert envelope.record_key == f"{SITE}:00060:2026-11-12T09:50:00Z"
    assert envelope.source_timestamp == "2026-11-12T09:50:00Z"
    assert envelope.payload_format == "json"
    assert json.loads(envelope.payload) == feature
    assert json.loads(envelope.payload)["properties"]["value"] == "1770"


def test_null_value_with_dry_qualifier_is_published_as_null() -> None:
    feature = load("continuous_dry_08062800.json")["features"][0]

    parsed = parse_feature(
        feature,
        producer_id="producer-test",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=("USGS-08062800",),
    )

    envelope = parsed.record.envelope
    assert envelope is not None
    properties = json.loads(envelope.payload)["properties"]
    assert properties["value"] is None
    assert properties["qualifier"] == ["DRY"]


def test_site_outside_the_watch_list_is_rejected() -> None:
    feature = load("latest_continuous_2series.json")["features"][0]

    parsed = parse_feature(
        feature,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=("USGS-99999999",),
    )

    assert parsed.record.rejection is not None
    assert parsed.record.rejection.reason == "unknown_station"


def test_feature_without_time_is_rejected() -> None:
    feature = copy.deepcopy(load("latest_continuous_2series.json")["features"][0])
    del feature["properties"]["time"]

    parsed = parse_feature(
        feature,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=(SITE,),
    )

    assert parsed.record.rejection is not None
    assert parsed.record.rejection.reason == "missing_identity"


def test_numeric_value_is_rejected_instead_of_being_coerced() -> None:
    feature = copy.deepcopy(load("latest_continuous_2series.json")["features"][0])
    feature["properties"]["value"] = 1770

    parsed = parse_feature(
        feature,
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=(SITE,),
    )

    assert parsed.record.rejection is not None
    assert parsed.record.rejection.reason == "bad_value_shape"


def test_non_object_feature_is_rejected() -> None:
    parsed = parse_feature(
        ["not", "a", "feature"],
        producer_id="p",
        ingested_at="2026-11-28T14:00:00Z",
        allowed_sites=(SITE,),
    )

    assert parsed.record.rejection is not None
    assert parsed.record.rejection.reason == "unparsable"


def test_poll_sends_one_request_for_the_whole_watch_list() -> None:
    payload = load("latest_continuous_2series.json")
    instance, publisher, _, session = producer(
        [FakeResponse(payload)], sites=(SITE, "USGS-01646501")
    )

    instance.poll_once()

    assert len(session.calls) == 1
    params = session.calls[0]["params"]
    assert params["monitoring_location_id"] == f"{SITE},USGS-01646501"
    assert params["parameter_code"] == "00060,00065"
    assert len(publisher.records) == 2


def test_second_poll_publishes_nothing_when_nothing_changed() -> None:
    payload = load("latest_continuous_2series.json")
    instance, publisher, _, _ = producer(
        [FakeResponse(payload), FakeResponse(copy.deepcopy(payload))]
    )

    first = instance.poll_once()
    second = instance.poll_once()

    assert first == 2
    assert second == 0
    assert len(publisher.records) == 2


def test_a_changed_value_is_published_again() -> None:
    first_payload = load("latest_continuous_2series.json")
    second_payload = copy.deepcopy(first_payload)
    second_payload["features"][0]["properties"]["value"] = "1800"
    instance, publisher, _, _ = producer(
        [FakeResponse(first_payload), FakeResponse(second_payload)]
    )

    instance.poll_once()
    published = instance.poll_once()

    assert published == 1
    assert len(publisher.records) == 3
    assert json.loads(publisher.records[-1].payload)["properties"]["value"] == "1800"


def test_keys_that_leave_the_response_are_forgotten() -> None:
    full = load("latest_continuous_2series.json")
    only_gauge_height = copy.deepcopy(full)
    only_gauge_height["features"] = [full["features"][1]]
    instance, publisher, _, _ = producer(
        [
            FakeResponse(full),
            FakeResponse(only_gauge_height),
            FakeResponse(copy.deepcopy(full)),
        ]
    )

    instance.poll_once()
    instance.poll_once()
    republished = instance.poll_once()

    assert republished == 1
    assert publisher.records[-1].record_key == f"{SITE}:00060:2026-11-12T09:50:00Z"


def test_missing_site_is_logged(caplog: pytest.LogCaptureFixture) -> None:
    payload = load("latest_continuous_2series.json")
    instance, _, _, _ = producer([FakeResponse(payload)], sites=(SITE, "USGS-00000001"))

    with caplog.at_level(logging.WARNING):
        instance.poll_once()

    assert (
        "no observation returned for 1 configured site(s): USGS-00000001" in caplog.text
    )


def test_http_error_raises_and_carries_the_status() -> None:
    instance, publisher, _, _ = producer([FakeResponse({}, status_code=429)])

    with pytest.raises(UsgsRequestError) as excinfo:
        instance.poll_once()

    assert excinfo.value.status_code == 429
    assert publisher.records == []


def test_response_without_features_raises() -> None:
    instance, _, _, _ = producer([FakeResponse(load("error_limit_exceeded.json"))])

    with pytest.raises(UsgsPayloadError, match="features"):
        instance.poll_once()


def test_non_json_response_raises() -> None:
    instance, _, _, _ = producer([FakeResponse(ValueError("no json"))])

    with pytest.raises(UsgsPayloadError, match="not JSON"):
        instance.poll_once()


def test_run_forever_does_not_poll_when_already_stopped() -> None:
    instance, _, _, session = producer(
        [FakeResponse(load("latest_continuous_2series.json"))]
    )
    stop = threading.Event()
    stop.set()

    instance.run_forever(stop)

    assert session.calls == []


def test_empty_station_list_is_refused() -> None:
    with pytest.raises(ValueError, match="station_ids"):
        UsgsWaterProducer(
            InMemoryPublisher(),
            InMemoryRejectionWriter(),
            producer_id="p",
            station_ids=(),
            parameters=("00060",),
            interval_seconds=300,
        )
