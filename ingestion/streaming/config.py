"""Producer configuration: TOML loading and loud validation.

Watch lists, endpoints and intervals live in ``producers.toml`` next to this
module, so changing a watched buoy or gauge does not touch producer code.

Everything is validated before a producer starts: an unknown key, an empty
list, a duplicate station, an interval below the floor or an identifier that
does not match the source format raises ``ConfigError`` and the process refuses
to start. A typo in a station id must fail at startup, not silently drop that
station from the watch list for days.
"""

from __future__ import annotations

import logging
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

DEFAULT_CONFIG_PATH = Path(__file__).with_name("producers.toml")
MIN_INTERVAL_SECONDS = 60

# Real ids are agency-prefixed ("USGS-07010000"); the bare digits are accepted
# and normalised, because that is how they appear in some USGS pages.
USGS_ID_PATTERN = re.compile(r"^(?:USGS-)?[0-9]{8,15}$")
NOAA_STATION_PATTERN = re.compile(r"^[A-Z0-9]{5}$")
PARAMETER_CODE_PATTERN = re.compile(r"^[0-9]{5}$")
REGULATION_VALUES = frozenset({"true", "partial", "false"})


class ConfigError(ValueError):
    """The producer configuration is missing, malformed or inconsistent."""


@dataclass(frozen=True, slots=True)
class UsgsStation:
    """A watched USGS gauge and how regulated its reach is."""

    id: str
    regulated: str


@dataclass(frozen=True, slots=True)
class EmcsConfig:
    """EMSC real-time WebSocket."""

    url: str


@dataclass(frozen=True, slots=True)
class UsgsConfig:
    """USGS Water Data polling configuration."""

    url: str
    interval_seconds: int
    parameters: tuple[str, ...]
    stations: tuple[UsgsStation, ...]


@dataclass(frozen=True, slots=True)
class NoaaConfig:
    """NOAA NDBC snapshot polling configuration."""

    url: str
    interval_seconds: int
    stations: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class GdacsConfig:
    """GDACS RSS polling configuration."""

    url: str
    interval_seconds: int


@dataclass(frozen=True, slots=True)
class StreamingConfig:
    """The whole producer configuration."""

    emsc: EmcsConfig
    usgs: UsgsConfig
    noaa: NoaaConfig
    gdacs: GdacsConfig


def normalize_usgs_id(value: str) -> str:
    """Return the agency-prefixed form of a USGS monitoring location id."""
    if not USGS_ID_PATTERN.match(value):
        raise ConfigError(f"{value!r} is not a USGS monitoring location id")
    return f"USGS-{value.removeprefix('USGS-')}"


def _table(data: dict[str, Any], name: str) -> dict[str, Any]:
    value = data.get(name)
    if not isinstance(value, dict):
        raise ConfigError(f"[{name}] section is missing")
    return value


def _reject_unknown_keys(table: dict[str, Any], allowed: set[str], where: str) -> None:
    unknown = sorted(set(table) - allowed)
    if unknown:
        raise ConfigError(f"{where} has unknown key(s): {', '.join(unknown)}")


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ConfigError(f"{where} must be a non-empty string")
    return value


def _url(value: Any, where: str, scheme: str) -> str:
    text = _text(value, where)
    if not text.startswith(scheme):
        raise ConfigError(f"{where} must start with {scheme!r}")
    return text


def _interval(value: Any, where: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigError(f"{where} must be an integer number of seconds")
    if value < MIN_INTERVAL_SECONDS:
        raise ConfigError(f"{where} must be at least {MIN_INTERVAL_SECONDS} seconds")
    return value


def _string_list(value: Any, where: str) -> tuple[str, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{where} must be a non-empty list")
    items = tuple(_text(item, f"{where}[{index}]") for index, item in enumerate(value))
    duplicates = sorted({item for item in items if items.count(item) > 1})
    if duplicates:
        raise ConfigError(f"{where} has duplicate value(s): {', '.join(duplicates)}")
    return items


def _usgs_stations(value: Any, where: str) -> tuple[UsgsStation, ...]:
    if not isinstance(value, list) or not value:
        raise ConfigError(f"{where} must be a non-empty list of tables")
    stations: list[UsgsStation] = []
    for index, entry in enumerate(value):
        entry_where = f"{where}[{index}]"
        if not isinstance(entry, dict):
            raise ConfigError(
                f"{entry_where} must be a table with 'id' and 'regulated'"
            )
        _reject_unknown_keys(entry, {"id", "regulated"}, entry_where)
        station_id = entry.get("id")
        if not isinstance(station_id, str) or not USGS_ID_PATTERN.match(station_id):
            raise ConfigError(
                f"{entry_where}.id {station_id!r} is not a USGS monitoring location id "
                "(expected 'USGS-' plus 8 to 15 digits, or the bare digits)"
            )
        regulated = _text(entry.get("regulated"), f"{entry_where}.regulated")
        if regulated not in REGULATION_VALUES:
            raise ConfigError(
                f"{entry_where}.regulated must be one of {sorted(REGULATION_VALUES)}"
            )
        stations.append(
            UsgsStation(id=normalize_usgs_id(station_id), regulated=regulated)
        )

    ids = [station.id for station in stations]
    duplicates = sorted({station_id for station_id in ids if ids.count(station_id) > 1})
    if duplicates:
        raise ConfigError(f"{where} has duplicate station(s): {', '.join(duplicates)}")
    return tuple(stations)


def _noaa_stations(value: Any, where: str) -> tuple[str, ...]:
    stations = _string_list(value, where)
    for station in stations:
        if not NOAA_STATION_PATTERN.match(station):
            raise ConfigError(
                f"{where} contains {station!r}, which is not a 5-character NDBC station id"
            )
    return stations


def _parameters(value: Any, where: str) -> tuple[str, ...]:
    parameters = _string_list(value, where)
    for parameter in parameters:
        if not PARAMETER_CODE_PATTERN.match(parameter):
            raise ConfigError(
                f"{where} contains {parameter!r}, which is not a 5-digit USGS parameter code"
            )
    return parameters


def parse_config(data: dict[str, Any]) -> StreamingConfig:
    """Validate a parsed TOML document and return the configuration."""
    _reject_unknown_keys(
        data, {"emsc", "usgs", "noaa", "gdacs"}, "the configuration file"
    )

    emsc = _table(data, "emsc")
    _reject_unknown_keys(emsc, {"url"}, "[emsc]")

    usgs = _table(data, "usgs")
    _reject_unknown_keys(
        usgs, {"url", "interval_seconds", "parameters", "stations"}, "[usgs]"
    )

    noaa = _table(data, "noaa")
    _reject_unknown_keys(noaa, {"url", "interval_seconds", "stations"}, "[noaa]")

    gdacs = _table(data, "gdacs")
    _reject_unknown_keys(gdacs, {"url", "interval_seconds"}, "[gdacs]")

    config = StreamingConfig(
        emsc=EmcsConfig(url=_url(emsc.get("url"), "[emsc].url", "wss://")),
        usgs=UsgsConfig(
            url=_url(usgs.get("url"), "[usgs].url", "https://"),
            interval_seconds=_interval(
                usgs.get("interval_seconds"), "[usgs].interval_seconds"
            ),
            parameters=_parameters(usgs.get("parameters"), "[usgs].parameters"),
            stations=_usgs_stations(usgs.get("stations"), "[usgs].stations"),
        ),
        noaa=NoaaConfig(
            url=_url(noaa.get("url"), "[noaa].url", "https://"),
            interval_seconds=_interval(
                noaa.get("interval_seconds"), "[noaa].interval_seconds"
            ),
            stations=_noaa_stations(noaa.get("stations"), "[noaa].stations"),
        ),
        gdacs=GdacsConfig(
            url=_url(gdacs.get("url"), "[gdacs].url", "https://"),
            interval_seconds=_interval(
                gdacs.get("interval_seconds"), "[gdacs].interval_seconds"
            ),
        ),
    )

    logger.info(
        "producer config loaded: %d USGS site(s) %s, %d NOAA station(s) %s, "
        "intervals USGS/NOAA/GDACS %s/%s/%ss",
        len(config.usgs.stations),
        config.usgs.parameters,
        len(config.noaa.stations),
        config.noaa.stations,
        config.usgs.interval_seconds,
        config.noaa.interval_seconds,
        config.gdacs.interval_seconds,
    )
    return config


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> StreamingConfig:
    """Read and validate the producer configuration from ``path``."""
    config_path = Path(path)
    try:
        with config_path.open("rb") as handle:
            data = tomllib.load(handle)
    except FileNotFoundError as exc:
        raise ConfigError(f"producer configuration not found: {config_path}") from exc
    except tomllib.TOMLDecodeError as exc:
        raise ConfigError(
            f"producer configuration is not valid TOML: {config_path}: {exc}"
        ) from exc
    return parse_config(data)
