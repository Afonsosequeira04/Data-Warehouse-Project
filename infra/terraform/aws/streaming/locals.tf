locals {
  # Every name is deterministic: a destroy followed by an apply recreates the
  # same bucket, so the Unity Catalog external location in the Databricks root
  # validates against it again without any change. Never rename these without
  # recreating the external location.
  landing_bucket = "${var.project_name}-stream-landing-${var.name_suffix}"
  # The quarantine bucket belongs to the persistent stack, so a rejected record
  # survives the destroy of this one; the default mirrors that stack's naming.
  quarantine_bucket   = var.quarantine_bucket_name != "" ? var.quarantine_bucket_name : "${var.project_name}-quarantine-${var.name_suffix}"
  stream_name         = "${var.project_name}-stream-${var.environment}-${var.name_suffix}"
  firehose_name       = "${var.project_name}-stream-s3-${var.environment}-${var.name_suffix}"
  ecr_repository      = "${var.project_name}-streaming-producers"
  ecs_cluster_name    = "${var.project_name}-streaming-${var.environment}-${var.name_suffix}"
  ecs_service_name    = "producers"
  task_family         = "${var.project_name}-streaming-producers-${var.environment}"
  producers_log_group = "/ecs/${var.project_name}-streaming-${var.environment}-${var.name_suffix}"
  firehose_log_group  = "/aws/kinesisfirehose/${var.project_name}-stream-${var.environment}-${var.name_suffix}"

  # One landing prefix for every source, no dynamic partitioning (ADR-013).
  # The hour is the Firehose arrival time in UTC; the source is a field of the
  # record and is what the Auto Loader streams filter on.
  landing_prefix       = "stream/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/hour=!{timestamp:HH}/"
  landing_error_prefix = "errors/year=!{timestamp:yyyy}/month=!{timestamp:MM}/day=!{timestamp:dd}/hour=!{timestamp:HH}/!{firehose:error-output-type}/"

  # The four sources the runtime starts and the health check expects. Keeping
  # one list avoids the task definition and the health check drifting apart.
  sources = [
    "emsc_earthquakes",
    "usgs_water_gauges",
    "noaa_ocean_buoys",
    "gdacs_disaster_alerts",
  ]

  account_id = data.aws_caller_identity.current.account_id
}
