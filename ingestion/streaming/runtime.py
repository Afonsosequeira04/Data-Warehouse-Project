"""Polling loop, bounded backoff and clean shutdown for the producers.

The loop is deliberately small: one poll call, a fixed interval, and exponential
backoff capped at five minutes when a poll fails. A failure never kills the
process, a slow poll never causes a hot loop, and SIGTERM/SIGINT stop the loop
between polls instead of in the middle of a write.
"""

from __future__ import annotations

import logging
import signal
import threading
import time
from collections.abc import Callable

logger = logging.getLogger(__name__)

MIN_BACKOFF_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 300.0
MIN_WAIT_SECONDS = 1.0


def install_signal_handlers(stop_event: threading.Event) -> None:
    """Stop the loop cleanly on SIGINT/SIGTERM."""

    def handle(signum: int, _frame: object) -> None:
        logger.info(
            "received %s, stopping after the current poll", signal.Signals(signum).name
        )
        stop_event.set()

    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, handle)


def next_backoff(failures: int) -> float:
    """Return the wait before the next attempt after ``failures`` failures."""
    if failures < 1:
        return MIN_BACKOFF_SECONDS
    return min(MIN_BACKOFF_SECONDS * 2 ** (failures - 1), MAX_BACKOFF_SECONDS)


def run_polling(
    poll_once: Callable[[], None],
    interval_seconds: int,
    stop_event: threading.Event,
    *,
    on_cycle: Callable[[str], None] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> None:
    """Call ``poll_once`` every ``interval_seconds`` until ``stop_event`` is set.

    ``on_cycle`` runs after every successful poll, including a poll that found
    nothing new, and is the liveness signal the health file records. It is
    never called for a failed poll: retries and backoff handle those, and a
    source that has not finished a poll for the whole silence window is what
    makes the container unhealthy.
    """
    failures = 0
    while not stop_event.is_set():
        started = clock()
        try:
            poll_once()
            failures = 0
            notify_cycle(on_cycle, "poll ok")
        except Exception:
            failures += 1
            delay = next_backoff(failures)
            logger.exception(
                "poll failed (%s consecutive failure(s)), retrying in %.0f s",
                failures,
                delay,
            )
            if stop_event.wait(delay):
                break
            continue

        elapsed = clock() - started
        if elapsed >= interval_seconds:
            logger.warning(
                "poll took %.1f s, longer than the %s s interval; starting the next one now",
                elapsed,
                interval_seconds,
            )
        wait = max(interval_seconds - elapsed, MIN_WAIT_SECONDS)
        if stop_event.wait(wait):
            break

    logger.info("polling loop stopped")


def notify_cycle(on_cycle: Callable[[str], None] | None, detail: str) -> None:
    """Run the cycle callback without letting it disturb the polling loop.

    A failure here is only a logging problem: the health file then ages and the
    container is replaced, which is the safe direction.
    """
    if on_cycle is None:
        return
    try:
        on_cycle(detail)
    except Exception:
        logger.exception("cycle callback failed; the health file will age")
