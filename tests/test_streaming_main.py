"""Tests for the container entrypoint: environment, wiring and liveness."""

from __future__ import annotations

import json
import socket
import threading
import time
from pathlib import Path

import pytest

from ingestion.streaming.config import (
    EmcsConfig,
    GdacsConfig,
    NoaaConfig,
    StreamingConfig,
    UsgsConfig,
    UsgsStation,
)
from ingestion.streaming.health import HealthFile, check
from ingestion.streaming.main import (
    SOURCES,
    StartupError,
    build_producers,
    load_settings,
    run,
)
from ingestion.streaming.publisher import InMemoryPublisher, InMemoryRejectionWriter


def _config() -> StreamingConfig:
    return StreamingConfig(
        emsc=EmcsConfig(url="wss://example.test/ws"),
        usgs=UsgsConfig(
            url="https://example.test/usgs",
            interval_seconds=300,
            parameters=("00060",),
            stations=(UsgsStation(id="USGS-07010000", regulated="false"),),
        ),
        noaa=NoaaConfig(
            url="https://example.test/noaa", interval_seconds=300, stations=("41001",)
        ),
        gdacs=GdacsConfig(url="https://example.test/gdacs", interval_seconds=300),
    )


def test_missing_environment_variables_are_named() -> None:
    with pytest.raises(StartupError) as excinfo:
        load_settings({})

    message = str(excinfo.value)
    assert "KINESIS_STREAM_NAME" in message
    assert "QUARANTINE_BUCKET" in message


def test_settings_have_defaults_and_a_derived_producer_id(tmp_path: Path) -> None:
    settings = load_settings(
        {"KINESIS_STREAM_NAME": "stream", "QUARANTINE_BUCKET": "bucket"}
    )

    assert settings.kinesis_stream == "stream"
    assert settings.quarantine_bucket == "bucket"
    assert settings.config_path.name == "producers.toml"
    assert settings.health_file == Path("/tmp/producers-health.json")
    assert settings.producer_id.startswith(socket.gethostname())


def test_a_blank_variable_counts_as_missing() -> None:
    with pytest.raises(StartupError):
        load_settings({"KINESIS_STREAM_NAME": "  ", "QUARANTINE_BUCKET": "bucket"})


def test_explicit_values_win(tmp_path: Path) -> None:
    settings = load_settings(
        {
            "KINESIS_STREAM_NAME": "stream",
            "QUARANTINE_BUCKET": "bucket",
            "PRODUCERS_CONFIG": str(tmp_path / "custom.toml"),
            "HEALTH_FILE": str(tmp_path / "health.json"),
            "PRODUCER_ID": "task-1",
        }
    )

    assert settings.config_path == tmp_path / "custom.toml"
    assert settings.health_file == tmp_path / "health.json"
    assert settings.producer_id == "task-1"


def test_every_source_gets_its_own_runner() -> None:
    health = HealthFile("/tmp/unused-health.json")
    runners = build_producers(
        _config(),
        InMemoryPublisher(),
        InMemoryRejectionWriter(),
        producer_id="test",
        health=health,
    )

    assert [source for source, _ in runners] == list(SOURCES)
    assert all(callable(runner) for _, runner in runners)


def _wait_for(predicate, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_run_keeps_going_when_one_producer_dies(tmp_path: Path) -> None:
    """A dead thread must not stop the others, and the health file must show it."""
    path = tmp_path / "health.json"
    health = HealthFile(path)
    stop = threading.Event()
    others_started = threading.Event()

    def alive(stop_event: threading.Event) -> None:
        health.mark_cycle("emsc_earthquakes", detail="poll ok")
        others_started.set()
        stop_event.wait()

    def dead(stop_event: threading.Event) -> None:
        raise RuntimeError("boom")

    producers = [("emsc_earthquakes", alive), ("gdacs_disaster_alerts", dead)]
    worker = threading.Thread(
        target=run, args=(producers, stop), kwargs={"health": health}
    )
    worker.start()

    assert others_started.wait(timeout=5)
    assert _wait_for(lambda: json.loads(path.read_text())["sources"])
    stop.set()
    worker.join(timeout=5)

    assert not worker.is_alive()
    problems = check(
        path,
        expected_sources=("emsc_earthquakes", "gdacs_disaster_alerts"),
        max_silence_seconds=900,
    )
    assert problems == ["gdacs_disaster_alerts: no cycle reported"]


def test_run_stops_every_thread_on_the_stop_event(tmp_path: Path) -> None:
    health = HealthFile(tmp_path / "health.json")
    stop = threading.Event()
    stopped: list[str] = []

    def runner(name: str):
        def inner(stop_event: threading.Event) -> None:
            health.mark_cycle(name, detail="poll ok")
            stop_event.wait()
            stopped.append(name)

        return inner

    producers = [(source, runner(source)) for source in SOURCES]
    worker = threading.Thread(
        target=run, args=(producers, stop), kwargs={"health": health}
    )
    worker.start()
    assert _wait_for(lambda: len(health.snapshot()["sources"]) == len(SOURCES))
    stop.set()
    worker.join(timeout=5)

    assert not worker.is_alive()
    assert sorted(stopped) == sorted(SOURCES)
