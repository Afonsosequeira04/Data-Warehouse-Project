"""Tests for the polling loop, backoff and shutdown handling."""

from __future__ import annotations

import logging
import signal

import pytest

from ingestion.streaming.runtime import (
    MAX_BACKOFF_SECONDS,
    MIN_BACKOFF_SECONDS,
    MIN_WAIT_SECONDS,
    install_signal_handlers,
    next_backoff,
    run_polling,
)


class FakeStopEvent:
    """Stand-in for threading.Event that never sleeps."""

    def __init__(self, stop_after_waits: int | None = None) -> None:
        self._set = False
        self.waits: list[float] = []
        self._stop_after_waits = stop_after_waits

    def is_set(self) -> bool:
        return self._set

    def set(self) -> None:
        self._set = True

    def wait(self, timeout: float | None = None) -> bool:
        self.waits.append(timeout if timeout is not None else -1.0)
        if (
            self._stop_after_waits is not None
            and len(self.waits) >= self._stop_after_waits
        ):
            self._set = True
        return self._set


def test_next_backoff_doubles_and_caps() -> None:
    assert next_backoff(0) == MIN_BACKOFF_SECONDS
    assert next_backoff(1) == 1.0
    assert next_backoff(2) == 2.0
    assert next_backoff(3) == 4.0
    assert next_backoff(20) == MAX_BACKOFF_SECONDS


def test_polling_loop_stops_after_the_first_interval() -> None:
    calls: list[int] = []
    stop = FakeStopEvent(stop_after_waits=1)

    run_polling(lambda: calls.append(1), 300, stop, clock=lambda: 0.0)  # type: ignore[arg-type]

    assert calls == [1]
    assert stop.waits == [300.0]


def test_polling_loop_backs_off_after_failures(
    caplog: pytest.LogCaptureFixture,
) -> None:
    attempts: list[int] = []
    stop = FakeStopEvent(stop_after_waits=3)

    def flaky() -> None:
        attempts.append(len(attempts) + 1)
        if len(attempts) <= 2:
            raise RuntimeError("source unreachable")

    with caplog.at_level(logging.ERROR):
        run_polling(flaky, 300, stop, clock=lambda: 0.0)  # type: ignore[arg-type]

    assert attempts == [1, 2, 3]
    assert stop.waits == [1.0, 2.0, 300.0]
    assert "2 consecutive failure(s)" in caplog.text


def test_polling_loop_does_not_hot_loop_when_a_poll_is_slow(
    caplog: pytest.LogCaptureFixture,
) -> None:
    stop = FakeStopEvent(stop_after_waits=1)
    times = iter([0.0, 400.0])

    with caplog.at_level(logging.WARNING):
        run_polling(lambda: None, 300, stop, clock=lambda: next(times))  # type: ignore[arg-type]

    assert stop.waits == [MIN_WAIT_SECONDS]
    assert "longer than the 300 s interval" in caplog.text


def test_signal_handler_sets_the_stop_event() -> None:
    stop = FakeStopEvent()
    previous_term = signal.getsignal(signal.SIGTERM)
    previous_int = signal.getsignal(signal.SIGINT)
    try:
        install_signal_handlers(stop)  # type: ignore[arg-type]
        signal.raise_signal(signal.SIGTERM)
    finally:
        signal.signal(signal.SIGTERM, previous_term)
        signal.signal(signal.SIGINT, previous_int)

    assert stop.is_set()


def test_on_cycle_runs_after_a_successful_poll_only() -> None:
    cycles: list[str] = []
    attempts: list[int] = []
    stop = FakeStopEvent(stop_after_waits=2)

    def flaky() -> None:
        attempts.append(len(attempts) + 1)
        if len(attempts) == 1:
            raise RuntimeError("source unreachable")

    run_polling(flaky, 300, stop, on_cycle=cycles.append, clock=lambda: 0.0)  # type: ignore[arg-type]

    assert attempts == [1, 2]
    assert cycles == ["poll ok"]


def test_a_failing_cycle_callback_does_not_break_the_loop(
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls: list[int] = []
    stop = FakeStopEvent(stop_after_waits=1)

    def boom(_detail: str) -> None:
        raise OSError("disk full")

    with caplog.at_level(logging.ERROR):
        run_polling(  # type: ignore[arg-type]
            lambda: calls.append(1), 300, stop, on_cycle=boom, clock=lambda: 0.0
        )

    assert calls == [1]
    assert "cycle callback failed" in caplog.text
