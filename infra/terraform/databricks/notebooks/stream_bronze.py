# Databricks notebook source
"""Load one streaming source from the S3 landing prefix into Bronze.

The job runs every ten minutes and this notebook processes whatever Firehose
delivered since the last checkpoint, then stops (`Trigger.AvailableNow()`). It is
near-real-time ingestion with incremental micro-batch processing, not real-time:
freshness is bounded by the Firehose buffer, the schedule and the run duration.

One task per source, four tasks in sequence. All four read the same landing
prefix and filter on the `source` column of the envelope; the separation is the
Bronze table and the checkpoint, not the S3 prefix (ADR-013).

The checkpoint and the schema location live in a Unity Catalog volume, never in
the landing bucket: the landing bucket is destroyed with the streaming stack and
losing a checkpoint with it would re-read already-ingested files.
"""

# COMMAND ----------

ALLOWED_SOURCES = (
    "emsc_earthquakes",
    "usgs_water_gauges",
    "noaa_ocean_buoys",
    "gdacs_disaster_alerts",
)

dbutils.widgets.text("source", "", "Source")  # noqa: F821
dbutils.widgets.text(  # noqa: F821
    "landing_path", "s3://REPLACE/stream", "Landing path"
)
dbutils.widgets.text(  # noqa: F821
    "checkpoint_root", "/Volumes/dwh_dev/bronze/stream_checkpoints", "Checkpoint root"
)
dbutils.widgets.text("catalog", "dwh_dev", "Catalog")  # noqa: F821
dbutils.widgets.text("schema", "bronze", "Schema")  # noqa: F821

source = dbutils.widgets.get("source").strip()  # noqa: F821
landing_path = dbutils.widgets.get("landing_path").strip()  # noqa: F821
checkpoint_root = dbutils.widgets.get("checkpoint_root").strip()  # noqa: F821
catalog = dbutils.widgets.get("catalog").strip()  # noqa: F821
schema = dbutils.widgets.get("schema").strip()  # noqa: F821

# Fail loudly: a typo must not silently create an empty table that looks like a
# working pipeline.
if source not in ALLOWED_SOURCES:
    raise ValueError(f"source must be one of {ALLOWED_SOURCES}, got {source!r}")
if landing_path.startswith("s3://REPLACE"):
    raise ValueError("landing_path was not provided by the job")
if not checkpoint_root.startswith("/Volumes/"):
    raise ValueError(
        f"checkpoint_root must be a Unity Catalog volume path, got {checkpoint_root!r}"
    )

print(f"source={source} landing={landing_path} checkpoints={checkpoint_root}")

# COMMAND ----------

from pyspark.sql import functions as F  # noqa: E402

table = f"{catalog}.{schema}.stream_{source}"
checkpoint = f"{checkpoint_root}/{source}"
schema_location = f"{checkpoint_root}/{source}/_schema"

# A fresh checkpoint resumes cleanly; an existing one continues without
# re-reading processed files (Auto Loader tracks the files it has seen).
stream = (
    spark.readStream.format("cloudFiles")
    .option("cloudFiles.format", "json")
    .option("cloudFiles.schemaLocation", schema_location)
    .option("cloudFiles.schemaEvolutionMode", "addNewColumns")
    .option("cloudFiles.includeExistingFiles", "true")
    .option("rescuedDataColumn", "_rescued_data")
    .load(landing_path)
    .where(F.col("source") == source)
    .withColumn("_source_file", F.col("_metadata.file_path"))
    .withColumn("_delivery_stream", F.lit("kinesis-firehose"))
    .withColumn("_ingested_at", F.current_timestamp())
)

query = (
    stream.writeStream.format("delta")
    .option("checkpointLocation", checkpoint)
    .option("mergeSchema", "true")
    .trigger(availableNow=True)
    .toTable(table)
)

# Wait for the single available-now batch so a failure fails the task, instead
# of ending the run while the write is still in progress.
query.awaitTermination()

print(f"{table}: batch written, checkpoint {checkpoint}")
