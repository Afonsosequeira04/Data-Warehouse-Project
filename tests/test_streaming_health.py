"""Tests for the container liveness signal.

The three cases the runtime has to distinguish are covered explicitly:

- healthy: every producer completed a cycle recently;
- dead thread: one producer vanished, the file itself is still fresh;
- stale heartbeat: the process hung, so even the file stopped being refreshed.
"""

from __future__ import annotations

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from ingestion.streaming.health import (
    DEFAULT_MAX_SILENCE_SECONDS,
    HealthFile,
    check,
    evaluate,
    main,
    read_health,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
SOURCES = (
    "emsc_earthquakes",
    "usgs_water_gauges",
    "noaa_ocean_buoys",
    "gdacs_disaster_alerts",
)


def _document(*, written_at: float, cycles: dict[str, float]) -> dict:
    return {
        "version": 1,
        "written_at": written_at,
        "sources": {
            name: {"last_cycle_at": value, "detail": "poll ok"}
            for name, value in cycles.items()
        },
    }


def test_every_source_cycled_recently_is_healthy() -> None:
    now = 1_000.0
    document = _document(written_at=now, cycles={s: now - 60 for s in SOURCES})

    assert (
        evaluate(
            document,
            now=now,
            expected_sources=SOURCES,
            max_silence_seconds=DEFAULT_MAX_SILENCE_SECONDS,
        )
        == []
    )


def test_a_quiet_source_is_healthy_because_cycles_do_not_require_publishing() -> None:
    """A source that published nothing for 10 minutes is still a working source."""
    now = 1_000.0
    cycles = {s: now - 30 for s in SOURCES}
    cycles["noaa_ocean_buoys"] = now - 600  # values unchanged, dedup skipped it

    assert (
        evaluate(
            document=_document(written_at=now, cycles=cycles),
            now=now,
            expected_sources=SOURCES,
            max_silence_seconds=DEFAULT_MAX_SILENCE_SECONDS,
        )
        == []
    )


def test_a_dead_thread_is_reported_while_the_file_stays_fresh() -> None:
    now = 1_000.0
    cycles = {s: now - 10 for s in SOURCES if s != "gdacs_disaster_alerts"}

    problems = evaluate(
        _document(written_at=now, cycles=cycles),
        now=now,
        expected_sources=SOURCES,
        max_silence_seconds=DEFAULT_MAX_SILENCE_SECONDS,
    )

    assert problems == ["gdacs_disaster_alerts: no cycle reported"]


def test_a_stalled_source_is_reported_with_its_last_detail() -> None:
    now = 1_000.0
    cycles = {s: now - 10 for s in SOURCES}
    cycles["usgs_water_gauges"] = now - 2_000
    document = _document(written_at=now, cycles=cycles)
    document["sources"]["usgs_water_gauges"]["detail"] = "poll failed"

    problems = evaluate(
        document,
        now=now,
        expected_sources=SOURCES,
        max_silence_seconds=DEFAULT_MAX_SILENCE_SECONDS,
    )

    assert problems == [
        "usgs_water_gauges: no cycle for 2000s (limit 900s, last detail 'poll failed')"
    ]


def test_a_stale_heartbeat_is_reported_even_with_fresh_cycles() -> None:
    """The producers may look fine while the process that refreshes the file hung."""
    now = 1_000.0
    cycles = {s: now for s in SOURCES}

    problems = evaluate(
        _document(written_at=now - 5_000, cycles=cycles),
        now=now,
        expected_sources=SOURCES,
        max_silence_seconds=DEFAULT_MAX_SILENCE_SECONDS,
    )

    assert problems == ["health file not refreshed for 5000s (limit 900s)"]


def test_a_missing_file_is_reported() -> None:
    problems = check("/nonexistent/producers-health.json", expected_sources=SOURCES)

    assert problems == ["health file /nonexistent/producers-health.json does not exist"]


def test_an_empty_file_is_not_silently_healthy() -> None:
    problems = evaluate(
        _document(written_at=1_000.0, cycles={}),
        now=1_000.0,
        expected_sources=(),
        max_silence_seconds=900,
    )

    assert problems == ["no producer has reported a cycle yet"]


@pytest.mark.parametrize(
    "content, expected",
    [
        ("not json", "is unreadable"),
        (json.dumps([1, 2, 3]), "is unreadable"),
        (
            json.dumps({"version": 99, "written_at": 1.0, "sources": {}}),
            "is unreadable",
        ),
        (json.dumps({"version": 1, "sources": {}}), "is unreadable"),
        (json.dumps({"version": 1, "written_at": 1.0}), "is unreadable"),
    ],
)
def test_a_malformed_file_is_reported(
    tmp_path: Path, content: str, expected: str
) -> None:
    path = tmp_path / "health.json"
    path.write_text(content, encoding="utf-8")

    problems = check(path, expected_sources=SOURCES)

    assert len(problems) == 1
    assert expected in problems[0]


def test_mark_cycle_writes_an_atomic_document(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    health = HealthFile(path, clock=lambda: 1_234.0)

    health.mark_cycle("emsc_earthquakes", detail="connected")

    assert json.loads(path.read_text(encoding="utf-8")) == {
        "version": 1,
        "written_at": 1_234.0,
        "sources": {
            "emsc_earthquakes": {"last_cycle_at": 1_234.0, "detail": "connected"}
        },
    }
    assert list(tmp_path.iterdir()) == [path], "temporary file left behind"


def test_concurrent_cycles_never_corrupt_the_file(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    health = HealthFile(path)
    errors: list[BaseException] = []

    def worker(source: str) -> None:
        try:
            for _ in range(50):
                health.mark_cycle(source)
                read_health(path)
        except (OSError, ValueError) as exc:  # pragma: no cover
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(s,)) for s in SOURCES]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert errors == []
    document = read_health(path)
    assert set(document["sources"]) == set(SOURCES)


def test_the_health_file_is_refreshed_by_the_heartbeat(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    health = HealthFile(path)
    health.mark_cycle("emsc_earthquakes")
    stop = threading.Event()
    from ingestion.streaming.health import start_heartbeat

    thread = start_heartbeat(health, stop, interval_seconds=0.01)
    time.sleep(0.05)
    stop.set()
    thread.join(timeout=1)

    assert not thread.is_alive()
    assert read_health(path)["written_at"] >= 0


def test_cli_reports_healthy(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    health = HealthFile(path)
    for source in SOURCES:
        health.mark_cycle(source, detail="poll ok")

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingestion.streaming.health",
            "--file",
            str(path),
            "--expect",
            ",".join(SOURCES),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0
    assert "healthy: every producer completed a cycle" in completed.stdout


def test_cli_reports_a_dead_thread_and_exits_non_zero(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    health = HealthFile(path)
    for source in SOURCES:
        health.mark_cycle(source)

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingestion.streaming.health",
            "--file",
            str(path),
            "--expect",
            ",".join(SOURCES) + ",emsc_earthquakes_duplicate",
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 1
    assert (
        "unhealthy: emsc_earthquakes_duplicate: no cycle reported" in completed.stderr
    )
    assert "healthy:" not in completed.stdout


def test_cli_reports_a_stale_heartbeat(tmp_path: Path) -> None:
    path = tmp_path / "health.json"
    now = time.time()
    path.write_text(
        json.dumps(
            _document(written_at=now - 10_000, cycles={s: now for s in SOURCES})
        ),
        encoding="utf-8",
    )

    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ingestion.streaming.health",
            "--file",
            str(path),
            "--expect",
            ",".join(SOURCES),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 1
    assert "health file not refreshed for" in completed.stderr


def test_main_returns_one_when_the_file_is_missing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["--file", str(tmp_path / "absent.json"), "--expect", "emsc"])

    assert exit_code == 1
    assert "does not exist" in capsys.readouterr().err
