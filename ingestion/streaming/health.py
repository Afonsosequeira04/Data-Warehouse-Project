"""Liveness signal shared by the producer process and the container health check.

The producers run in one process and the ECS health check runs in another, so
liveness travels through a small JSON file written atomically by the runtime::

    {"version": 1,
     "written_at": 1764547200.0,
     "sources": {"emsc_earthquakes": {"last_cycle_at": 1764547190.0,
                                      "detail": "connected"}}}

What counts as a **cycle** (the only liveness signal):

- a polling producer marks one after each successful poll, even when the poll
  returns no new records, because "the source was reached and had nothing new"
  is a finished unit of work;
- the EMSC consumer marks one when the socket is established, when a frame is
  handled, and on a keepalive tick while the socket stays open.

Publishing is deliberately **not** the signal. Deduplication, a quiet source (an
hour without an earthquake, a buoy snapshot whose values did not change) or a
conditional request answered with ``304`` can leave the publisher idle for a
long time while every producer works normally, so "no publish" must never make
a container unhealthy. Conversely a failed poll is not a cycle: bounded retries
and backoff already handle transient failures, and a source that has not
completed a cycle for the whole silence window is a real degradation.

The container is healthy when the file itself was refreshed recently (the
runtime refreshes it on a timer, so a hung process is visible) and every
expected source has a cycle younger than the maximum silence, which defaults to
three poll intervals. ``python -m ingestion.streaming.health`` is the command
the container health check runs: it exits non-zero and prints every problem.

The module imports no AWS client and reads only its own file, so it is testable
without credentials and without a running container.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

HEALTH_FILE_ENV = "HEALTH_FILE"
MAX_SILENCE_ENV = "HEALTH_MAX_SILENCE_SECONDS"
EXPECTED_SOURCES_ENV = "HEALTH_EXPECTED_SOURCES"
DEFAULT_HEALTH_FILE = Path("/tmp/producers-health.json")
DEFAULT_MAX_SILENCE_SECONDS = 900.0
FILE_VERSION = 1


class HealthFileError(ValueError):
    """The health document exists but is unreadable or malformed."""


@dataclass(frozen=True, slots=True)
class SourceCycle:
    """Last completed unit of work for one producer."""

    last_cycle_at: float
    detail: str = ""


@dataclass
class HealthFile:
    """Write the shared health document as producers make progress.

    Every write is atomic (temporary file in the same directory plus
    ``os.replace``), so the health check never reads a half-written document.
    The object is thread safe: the polling producers, the EMSC consumer and the
    runtime heartbeat all touch it from different threads.
    """

    path: Path = DEFAULT_HEALTH_FILE
    clock: Callable[[], float] = field(default=time.time)
    _sources: dict[str, SourceCycle] = field(default_factory=dict, init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    def __init__(
        self,
        path: str | Path = DEFAULT_HEALTH_FILE,
        *,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.path = Path(path)
        self.clock = clock
        self._sources = {}
        self._lock = threading.Lock()

    def mark_cycle(self, source: str, *, detail: str = "") -> None:
        """Record that ``source`` finished one unit of work."""
        if not source:
            raise ValueError("source must not be empty")
        with self._lock:
            self._sources[source] = SourceCycle(
                last_cycle_at=self.clock(), detail=detail
            )
            self._write_locked()

    def refresh(self) -> None:
        """Rewrite the document so ``written_at`` stays current."""
        with self._lock:
            self._write_locked()

    def snapshot(self) -> dict[str, Any]:
        """Return the document that would be written right now."""
        with self._lock:
            return self._document_locked()

    def _document_locked(self) -> dict[str, Any]:
        return {
            "version": FILE_VERSION,
            "written_at": self.clock(),
            "sources": {
                name: {"last_cycle_at": value.last_cycle_at, "detail": value.detail}
                for name, value in sorted(self._sources.items())
            },
        }

    def _write_locked(self) -> None:
        document = self._document_locked()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        descriptor, temporary = tempfile.mkstemp(
            dir=str(self.path.parent), prefix=f".{self.path.name}.", suffix=".tmp"
        )
        try:
            with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
                json.dump(document, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except BaseException:
            Path(temporary).unlink(missing_ok=True)
            raise


def start_heartbeat(
    health: HealthFile,
    stop_event: threading.Event,
    *,
    interval_seconds: float = 30.0,
) -> threading.Thread:
    """Refresh the health file on a timer until ``stop_event`` is set.

    The thread is a daemon: a stuck producer must not stop the process from
    exiting on SIGTERM. Once it stops refreshing, a hung process looks stale to
    the health check, which is the intent.
    """

    def loop() -> None:
        while not stop_event.wait(interval_seconds):
            try:
                health.refresh()
            except OSError:  # pragma: no cover - disk errors are not expected
                logger.exception("could not refresh the health file")

    thread = threading.Thread(target=loop, name="health-heartbeat", daemon=True)
    thread.start()
    return thread


def read_health(path: str | Path) -> dict[str, Any]:
    """Read and minimally validate the health document."""
    document = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(document, dict):
        raise HealthFileError("health file is not a JSON object")
    if document.get("version") != FILE_VERSION:
        raise HealthFileError(
            f"unsupported health file version {document.get('version')!r}"
        )
    written_at = document.get("written_at")
    if isinstance(written_at, bool) or not isinstance(written_at, (int, float)):
        raise HealthFileError("health file has no numeric written_at")
    sources = document.get("sources")
    if not isinstance(sources, dict):
        raise HealthFileError("health file has no sources object")
    return document


def _number(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    return float(value)


def evaluate(
    document: Mapping[str, Any],
    *,
    now: float,
    expected_sources: Iterable[str],
    max_silence_seconds: float,
) -> list[str]:
    """Return every problem found; an empty list means healthy."""
    problems: list[str] = []

    written_at = _number(document.get("written_at"))
    if written_at is None:
        problems.append("health file has no numeric written_at")
    else:
        file_age = now - written_at
        if file_age > max_silence_seconds:
            problems.append(
                f"health file not refreshed for {file_age:.0f}s "
                f"(limit {max_silence_seconds:.0f}s)"
            )

    sources = document.get("sources")
    if not isinstance(sources, Mapping):
        return problems + ["health file has no sources object"]

    expected = list(expected_sources)
    if not expected and not sources:
        problems.append("no producer has reported a cycle yet")

    for source in expected:
        entry = sources.get(source)
        if not isinstance(entry, Mapping):
            problems.append(f"{source}: no cycle reported")
            continue
        last_cycle_at = _number(entry.get("last_cycle_at"))
        if last_cycle_at is None:
            problems.append(f"{source}: last_cycle_at is missing")
            continue
        silence = now - last_cycle_at
        if silence > max_silence_seconds:
            detail = entry.get("detail") or "no detail"
            problems.append(
                f"{source}: no cycle for {silence:.0f}s "
                f"(limit {max_silence_seconds:.0f}s, last detail {detail!r})"
            )

    return problems


def check(
    path: str | Path,
    *,
    expected_sources: Iterable[str] = (),
    max_silence_seconds: float = DEFAULT_MAX_SILENCE_SECONDS,
    now: float | None = None,
) -> list[str]:
    """Read ``path`` and return the problems found, if any."""
    try:
        document = read_health(path)
    except FileNotFoundError:
        return [f"health file {path} does not exist"]
    except (OSError, ValueError) as exc:
        return [f"health file {path} is unreadable: {exc}"]
    return evaluate(
        document,
        now=time.time() if now is None else now,
        expected_sources=expected_sources,
        max_silence_seconds=max_silence_seconds,
    )


def _split_sources(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


def _positive_float(value: str) -> float:
    number = float(value)
    if number <= 0:
        raise argparse.ArgumentTypeError("must be greater than zero")
    return number


def main(argv: list[str] | None = None) -> int:
    """Entry point for the container health check."""
    parser = argparse.ArgumentParser(
        prog="python -m ingestion.streaming.health",
        description="Fail when a producer stopped making progress.",
    )
    parser.add_argument(
        "--file",
        default=os.environ.get(HEALTH_FILE_ENV, str(DEFAULT_HEALTH_FILE)),
        help="path to the health file written by the runtime",
    )
    parser.add_argument(
        "--max-silence",
        type=_positive_float,
        default=_positive_float(
            os.environ.get(MAX_SILENCE_ENV, str(DEFAULT_MAX_SILENCE_SECONDS))
        ),
        help="seconds without a cycle before a source is considered stalled",
    )
    parser.add_argument(
        "--expect",
        default=os.environ.get(EXPECTED_SOURCES_ENV, ""),
        help="comma-separated sources that must be healthy",
    )
    arguments = parser.parse_args(argv)

    problems = check(
        arguments.file,
        expected_sources=_split_sources(arguments.expect),
        max_silence_seconds=arguments.max_silence,
    )
    if problems:
        for problem in problems:
            print(f"unhealthy: {problem}", file=sys.stderr)
        return 1
    print("healthy: every producer completed a cycle within the limit")
    return 0


if __name__ == "__main__":
    sys.exit(main())
