# Container image for the always-on producers (ADR-010, ADR-013).
#
# Build from the repository root, because the build needs pyproject.toml and the
# whole ingestion package:
#
#     docker build -f ingestion/streaming/Dockerfile -t p4c-producers .
#
# The image carries the four producers, the health check command and nothing
# else. Configuration comes from the task definition's environment and
# permissions come from the task role; no credential is baked in.

FROM python:3.12-slim AS build

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /build

COPY pyproject.toml README.md ./
COPY ingestion ./ingestion

RUN python -m pip install --prefix=/install .


FROM python:3.12-slim

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HEALTH_FILE=/tmp/producers-health.json \
    HEALTH_EXPECTED_SOURCES=emsc_earthquakes,usgs_water_gauges,noaa_ocean_buoys,gdacs_disaster_alerts \
    HEALTH_MAX_SILENCE_SECONDS=900

COPY --from=build /install /usr/local

RUN useradd --create-home --uid 10001 producer
USER producer
WORKDIR /home/producer

# Liveness runs in its own process and only reads the file the producer process
# keeps refreshing. The same command is used by the ECS task definition, so a
# local `docker run` behaves like the deployed task.
HEALTHCHECK --interval=30s --timeout=5s --start-period=120s --retries=3 \
    CMD ["python", "-m", "ingestion.streaming.health"]

CMD ["python", "-m", "ingestion.streaming.main"]
