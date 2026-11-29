"""Tests for producer configuration loading and validation."""

from __future__ import annotations

import copy
from pathlib import Path

import pytest

from ingestion.streaming.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    load_config,
    normalize_usgs_id,
    parse_config,
)

USGS_IDS = (
    "USGS-07010000",
    "USGS-06813500",
    "USGS-09404200",
    "USGS-07194500",
    "USGS-03294500",
    "USGS-13269000",
    "USGS-07336820",
    "USGS-08361000",
)

NOAA_IDS = (
    "42001",
    "42036",
    "41044",
    "41046",
    "44013",
    "46002",
    "46047",
    "46059",
    "51002",
    "51101",
    "41009",
    "46026",
)


def base_config() -> dict[str, object]:
    return {
        "emsc": {"url": "wss://www.seismicportal.eu/standing_order/websocket"},
        "usgs": {
            "url": "https://api.waterdata.usgs.gov/ogcapi/v1/collections/latest-continuous/items",
            "interval_seconds": 300,
            "parameters": ["00060", "00065"],
            "stations": [{"id": station, "regulated": "true"} for station in USGS_IDS],
        },
        "noaa": {
            "url": "https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt",
            "interval_seconds": 300,
            "stations": list(NOAA_IDS),
        },
        "gdacs": {"url": "https://www.gdacs.org/xml/rss.xml", "interval_seconds": 300},
    }


def test_shipped_configuration_loads() -> None:
    config = load_config(DEFAULT_CONFIG_PATH)

    assert [station.id for station in config.usgs.stations] == list(USGS_IDS)
    assert {station.regulated for station in config.usgs.stations} == {
        "true",
        "partial",
    }
    assert config.usgs.parameters == ("00060", "00065")
    assert config.usgs.interval_seconds == 300
    assert list(config.noaa.stations) == list(NOAA_IDS)
    assert config.noaa.interval_seconds == 300
    assert config.gdacs.interval_seconds == 300
    assert config.emsc.url.startswith("wss://")


@pytest.mark.parametrize("station_id", USGS_IDS)
def test_usgs_regex_accepts_the_eight_prefixed_ids(station_id: str) -> None:
    config = parse_config(base_config())

    assert station_id in [station.id for station in config.usgs.stations]
    assert normalize_usgs_id(station_id) == station_id


def test_usgs_bare_digits_are_normalised() -> None:
    assert normalize_usgs_id("07010000") == "USGS-07010000"


@pytest.mark.parametrize(
    "station_id",
    ["USGS-0701000", "USGS-07010000X", "usgs-07010000", "USGS-", "07010000A", ""],
)
def test_usgs_regex_rejects_malformed_ids(station_id: str) -> None:
    data = base_config()
    data["usgs"]["stations"] = [{"id": station_id, "regulated": "true"}]  # type: ignore[index]

    with pytest.raises(ConfigError, match="USGS monitoring location id"):
        parse_config(data)


def test_unknown_top_level_section_is_rejected() -> None:
    data = base_config()
    data["firms"] = {}

    with pytest.raises(ConfigError, match="unknown key"):
        parse_config(data)


def test_unknown_key_inside_a_section_is_rejected() -> None:
    data = base_config()
    data["noaa"]["timeout_seconds"] = 30  # type: ignore[index]

    with pytest.raises(ConfigError, match=r"\[noaa\] has unknown key"):
        parse_config(data)


def test_missing_section_is_rejected() -> None:
    data = base_config()
    del data["gdacs"]

    with pytest.raises(ConfigError, match=r"\[gdacs\] section is missing"):
        parse_config(data)


def test_duplicate_noaa_station_is_rejected() -> None:
    data = base_config()
    data["noaa"]["stations"] = ["42001", "42001"]  # type: ignore[index]

    with pytest.raises(ConfigError, match="duplicate"):
        parse_config(data)


def test_duplicate_usgs_station_is_rejected() -> None:
    data = base_config()
    data["usgs"]["stations"] = [  # type: ignore[index]
        {"id": "USGS-07010000", "regulated": "true"},
        {"id": "07010000", "regulated": "true"},
    ]

    with pytest.raises(ConfigError, match="duplicate station"):
        parse_config(data)


def test_empty_watch_list_is_rejected() -> None:
    data = base_config()
    data["noaa"]["stations"] = []  # type: ignore[index]

    with pytest.raises(ConfigError, match="non-empty list"):
        parse_config(data)


def test_interval_below_the_floor_is_rejected() -> None:
    data = base_config()
    data["gdacs"]["interval_seconds"] = 30  # type: ignore[index]

    with pytest.raises(ConfigError, match="at least 60 seconds"):
        parse_config(data)


def test_interval_must_be_an_integer() -> None:
    data = base_config()
    data["gdacs"]["interval_seconds"] = 300.5  # type: ignore[index]

    with pytest.raises(ConfigError, match="integer number of seconds"):
        parse_config(data)


def test_boolean_interval_is_rejected() -> None:
    data = base_config()
    data["gdacs"]["interval_seconds"] = True  # type: ignore[index]

    with pytest.raises(ConfigError, match="integer number of seconds"):
        parse_config(data)


def test_unknown_regulated_value_is_rejected() -> None:
    data = base_config()
    data["usgs"]["stations"] = [{"id": "USGS-07010000", "regulated": "maybe"}]  # type: ignore[index]

    with pytest.raises(ConfigError, match="regulated"):
        parse_config(data)


def test_station_table_requires_regulated_flag() -> None:
    data = base_config()
    data["usgs"]["stations"] = [{"id": "USGS-07010000"}]  # type: ignore[index]

    with pytest.raises(ConfigError, match="regulated"):
        parse_config(data)


def test_noaa_station_must_have_five_characters() -> None:
    data = base_config()
    data["noaa"]["stations"] = ["4200"]  # type: ignore[index]

    with pytest.raises(ConfigError, match="NDBC station id"):
        parse_config(data)


def test_parameter_code_must_have_five_digits() -> None:
    data = base_config()
    data["usgs"]["parameters"] = ["060"]  # type: ignore[index]

    with pytest.raises(ConfigError, match="parameter code"):
        parse_config(data)


def test_emsc_url_must_be_a_websocket() -> None:
    data = base_config()
    data["emsc"]["url"] = "https://www.seismicportal.eu/standing_order"  # type: ignore[index]

    with pytest.raises(ConfigError, match="wss://"):
        parse_config(data)


def test_load_config_reports_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not found"):
        load_config(tmp_path / "missing.toml")


def test_load_config_reports_invalid_toml(tmp_path: Path) -> None:
    path = tmp_path / "producers.toml"
    path.write_text("[gdacs\nurl = 1\n", encoding="utf-8")

    with pytest.raises(ConfigError, match="not valid TOML"):
        load_config(path)


def test_parse_config_does_not_mutate_input() -> None:
    data = base_config()
    before = copy.deepcopy(data)

    parse_config(data)

    assert data == before
