"""Container entrypoint: one process, four producers, one publisher.

The always-on runtime is deliberately a single process with one thread per
source (ADR-010). This module is the only place that knows about all four
producers, the Kinesis publisher, the S3 quarantine writer and the health file;
the source modules stay independent and testable without AWS.

Configuration is read from the environment and validated before any thread
starts, so a missing variable fails the task immediately and visibly instead of
running a half-configured container:

    KINESIS_STREAM_NAME   required, the stream the producers publish to
    QUARANTINE_BUCKET     required, the bucket for rejected records
    PRODUCERS_CONFIG      optional, defaults to the packaged producers.toml
    HEALTH_FILE           optional, defaults to /tmp/producers-health.json
    LOG_LEVEL             optional, defaults to INFO
    PRODUCER_ID           optional, defaults to hostname-pid

Nothing here reads a credential: the task role provides the AWS permissions.
"""

from __future__ import annotations

import logging
import os
import socket
import sys
import threading
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from ingestion.streaming.config import (
    DEFAULT_CONFIG_PATH,
    ConfigError,
    StreamingConfig,
    load_config,
)
from ingestion.streaming.emsc import SOURCE as EMSC_SOURCE
from ingestion.streaming.emsc import EmscProducer
from ingestion.streaming.gdacs import SOURCE as GDACS_SOURCE
from ingestion.streaming.gdacs import GdacsProducer
from ingestion.streaming.health import (
    DEFAULT_HEALTH_FILE,
    HealthFile,
    start_heartbeat,
)
from ingestion.streaming.kinesis_publisher import KinesisPublisher
from ingestion.streaming.noaa_buoys import SOURCE as NOAA_SOURCE
from ingestion.streaming.noaa_buoys import NoaaBuoysProducer
from ingestion.streaming.publisher import Publisher, RejectionWriter
from ingestion.streaming.quarantine import S3QuarantineWriter
from ingestion.streaming.runtime import install_signal_handlers
from ingestion.streaming.usgs_water import SOURCE as USGS_SOURCE
from ingestion.streaming.usgs_water import UsgsWaterProducer

logger = logging.getLogger(__name__)

SOURCES: tuple[str, ...] = (
    EMSC_SOURCE,
    USGS_SOURCE,
    NOAA_SOURCE,
    GDACS_SOURCE,
)
ENV_KINESIS_STREAM = "KINESIS_STREAM_NAME"
ENV_QUARANTINE_BUCKET = "QUARANTINE_BUCKET"
ENV_CONFIG_PATH = "PRODUCERS_CONFIG"
ENV_LOG_LEVEL = "LOG_LEVEL"
ENV_PRODUCER_ID = "PRODUCER_ID"
HEARTBEAT_SECONDS = 30.0

ProducerRunner = Callable[[threading.Event], None]


class StartupError(RuntimeError):
    """The process cannot start: configuration is missing or invalid."""


@dataclass(frozen=True, slots=True)
class Settings:
    """Everything the process needs from the environment."""

    kinesis_stream: str
    quarantine_bucket: str
    config_path: Path
    health_file: Path
    producer_id: str


def load_settings(environ: Mapping[str, str]) -> Settings:
    """Read and validate the environment, failing loudly on anything missing."""
    stream = environ.get(ENV_KINESIS_STREAM, "").strip()
    bucket = environ.get(ENV_QUARANTINE_BUCKET, "").strip()
    missing = [
        name
        for name, value in (
            (ENV_KINESIS_STREAM, stream),
            (ENV_QUARANTINE_BUCKET, bucket),
        )
        if not value
    ]
    if missing:
        raise StartupError(
            "missing required environment variable(s): " + ", ".join(missing)
        )
    producer_id = environ.get(ENV_PRODUCER_ID, "").strip() or (
        f"{socket.gethostname()}-{os.getpid()}"
    )
    return Settings(
        kinesis_stream=stream,
        quarantine_bucket=bucket,
        config_path=Path(environ.get(ENV_CONFIG_PATH, "") or DEFAULT_CONFIG_PATH),
        health_file=Path(environ.get("HEALTH_FILE", "") or DEFAULT_HEALTH_FILE),
        producer_id=producer_id,
    )


def build_producers(
    config: StreamingConfig,
    publisher: Publisher,
    rejection_writer: RejectionWriter,
    *,
    producer_id: str,
    health: HealthFile | None = None,
) -> list[tuple[str, ProducerRunner]]:
    """Build one runner per source, each reporting its own cycles."""

    def cycler(source: str) -> Callable[[str], None] | None:
        if health is None:
            return None
        return lambda detail: health.mark_cycle(source, detail=detail)

    emsc = EmscProducer(
        publisher, rejection_writer, producer_id=producer_id, url=config.emsc.url
    )
    usgs = UsgsWaterProducer(
        publisher,
        rejection_writer,
        producer_id=producer_id,
        station_ids=[station.id for station in config.usgs.stations],
        parameters=list(config.usgs.parameters),
        interval_seconds=config.usgs.interval_seconds,
        url=config.usgs.url,
    )
    noaa = NoaaBuoysProducer(
        publisher,
        rejection_writer,
        producer_id=producer_id,
        station_ids=list(config.noaa.stations),
        interval_seconds=config.noaa.interval_seconds,
        url=config.noaa.url,
    )
    gdacs = GdacsProducer(
        publisher,
        rejection_writer,
        producer_id=producer_id,
        interval_seconds=config.gdacs.interval_seconds,
        url=config.gdacs.url,
    )

    return [
        (
            EMSC_SOURCE,
            lambda stop, p=emsc: p.run_forever(stop, on_cycle=cycler(EMSC_SOURCE)),
        ),
        (
            USGS_SOURCE,
            lambda stop, p=usgs: p.run_forever(stop, on_cycle=cycler(USGS_SOURCE)),
        ),
        (
            NOAA_SOURCE,
            lambda stop, p=noaa: p.run_forever(stop, on_cycle=cycler(NOAA_SOURCE)),
        ),
        (
            GDACS_SOURCE,
            lambda stop, p=gdacs: p.run_forever(stop, on_cycle=cycler(GDACS_SOURCE)),
        ),
    ]


def run(
    producers: Sequence[tuple[str, ProducerRunner]],
    stop_event: threading.Event,
    *,
    health: HealthFile | None = None,
    heartbeat_seconds: float = HEARTBEAT_SECONDS,
) -> None:
    """Start every producer and block until ``stop_event`` is set.

    Each thread catches its own unexpected exception: if one producer dies, the
    others keep publishing, the thread is gone, and its source stops reporting
    cycles, which is exactly what makes the container unhealthy.
    """
    threads: list[threading.Thread] = []
    for source, runner in producers:
        thread = threading.Thread(
            target=_run_guarded,
            args=(source, runner, stop_event),
            name=f"producer-{source}",
        )
        thread.start()
        threads.append(thread)

    if health is not None:
        start_heartbeat(health, stop_event, interval_seconds=heartbeat_seconds)
    else:  # pragma: no cover - the container always has a health file
        logger.warning("no health file configured; liveness is not reported")

    for thread in threads:
        thread.join()
    logger.info("every producer thread stopped")


def _run_guarded(
    source: str, runner: ProducerRunner, stop_event: threading.Event
) -> None:
    try:
        runner(stop_event)
    except Exception:
        logger.exception(
            "producer %s died; its source will stop reporting cycles", source
        )


def _configure_logging(level_name: str) -> None:
    level = getattr(logging, level_name.strip().upper(), None)
    if not isinstance(level, int):
        level = logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s [%(threadName)s] %(name)s: %(message)s",
        stream=sys.stdout,
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Start the producers and block until SIGTERM/SIGINT."""
    del argv  # no command-line interface: the container is configured by env
    _configure_logging(os.environ.get(ENV_LOG_LEVEL, "INFO"))

    try:
        settings = load_settings(os.environ)
        config = load_config(settings.config_path)
    except (StartupError, ConfigError) as exc:
        logger.critical("cannot start: %s", exc)
        return 2

    logger.info(
        "starting %d producer(s) for stream %r, quarantine bucket %r, producer id %r",
        len(SOURCES),
        settings.kinesis_stream,
        settings.quarantine_bucket,
        settings.producer_id,
    )
    publisher = KinesisPublisher(settings.kinesis_stream)
    rejection_writer = S3QuarantineWriter(settings.quarantine_bucket)
    health = HealthFile(settings.health_file)
    stop_event = threading.Event()
    install_signal_handlers(stop_event)

    producers = build_producers(
        config,
        publisher,
        rejection_writer,
        producer_id=settings.producer_id,
        health=health,
    )
    try:
        run(producers, stop_event, health=health)
    finally:
        publisher.close()
    logger.info("producer process stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
