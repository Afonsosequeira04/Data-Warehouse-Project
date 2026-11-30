# Streaming landing path in Unity Catalog (ADR-013).
#
# New resources only: a read-only policy on the landing bucket, attached to the
# existing storage-credential role, a new external location, the checkpoint
# volume and the scheduled job. Nothing already in the workspace is modified in
# place, so a plan against this root must show additions and no in-place change.
#
# The bucket name is derived from the same expression the streaming root uses
# (`<project>-stream-landing-<suffix>`), not from its state. That keeps the plan
# clean after the streaming stack is destroyed and re-applied: the external
# location points at the same URL every time.

locals {
  stream_landing_bucket = (
    var.stream_landing_bucket_name != ""
    ? var.stream_landing_bucket_name
    : "${var.project_name}-stream-landing-${var.name_suffix}"
  )

  stream_checkpoint_volume = "stream_checkpoints"
  stream_checkpoint_root   = "/Volumes/dwh_dev/bronze/${local.stream_checkpoint_volume}"
  stream_landing_path      = "s3://${local.stream_landing_bucket}/stream"

  # One task per source, chained in sequence. The cron runs every ten minutes;
  # each task processes whatever landed since its checkpoint and stops.
  stream_sources = [
    "emsc_earthquakes",
    "gdacs_disaster_alerts",
    "noaa_ocean_buoys",
    "usgs_water_gauges",
  ]
}

resource "aws_iam_policy" "databricks_stream_landing_read" {
  name        = "${var.project_name}-databricks-stream-landing-read-${var.environment}-${var.name_suffix}"
  description = "Read-only access to the streaming landing bucket for the Databricks storage credential"

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      {
        Sid    = "StreamLandingReadOnly"
        Effect = "Allow"
        Action = [
          "s3:GetObject",
          "s3:ListBucket",
          "s3:GetBucketLocation",
        ]
        Resource = [
          "arn:${data.aws_partition.current.partition}:s3:::${local.stream_landing_bucket}",
          "arn:${data.aws_partition.current.partition}:s3:::${local.stream_landing_bucket}/*",
        ]
      },
    ]
  })
}

resource "aws_iam_role_policy_attachment" "databricks_stream_landing_read" {
  role       = aws_iam_role.databricks_storage_credential.name
  policy_arn = aws_iam_policy.databricks_stream_landing_read.arn
}

resource "databricks_external_location" "stream_landing" {
  name            = "${var.project_name}-${var.environment}-${var.name_suffix}-stream-landing"
  credential_name = databricks_storage_credential.s3.name
  url             = "s3://${local.stream_landing_bucket}"
  read_only       = true
  comment         = "S3 landing prefix delivered by Firehose (ADR-013)"
  skip_validation = var.storage_credential_external_id == "0000"

  depends_on = [aws_iam_role_policy_attachment.databricks_stream_landing_read]
}

resource "databricks_volume" "stream_checkpoints" {
  name         = local.stream_checkpoint_volume
  catalog_name = databricks_catalog.dwh_dev.name
  schema_name  = databricks_schema.bronze.name
  volume_type  = "MANAGED"
  comment      = "Auto Loader checkpoints and schema locations for the streaming Bronze tables"
}

resource "databricks_notebook" "stream_bronze" {
  path     = "/Shared/${var.project_name}/streaming/stream_bronze"
  language = "PYTHON"
  source   = "${path.module}/notebooks/stream_bronze.py"
}

resource "databricks_job" "stream_bronze" {
  name                = "${var.project_name}-stream-bronze-${var.environment}"
  performance_target  = "STANDARD"
  max_concurrent_runs = 1
  timeout_seconds     = 1800

  schedule {
    quartz_cron_expression = "0 */10 * * * ?"
    timezone_id            = "UTC"
    # Created paused: the job only runs while the streaming stack is applied,
    # and the runbook resumes it after the apply and pauses it before the
    # destroy. A paused job cannot burn Free Edition quota failing against a
    # bucket that no longer exists.
    pause_status = "PAUSED"
  }

  task {
    task_key = "emsc_earthquakes"

    notebook_task {
      notebook_path = databricks_notebook.stream_bronze.workspace_path
      base_parameters = {
        source          = "emsc_earthquakes"
        landing_path    = local.stream_landing_path
        checkpoint_root = local.stream_checkpoint_root
      }
    }
  }

  task {
    task_key = "gdacs_disaster_alerts"

    depends_on {
      task_key = "emsc_earthquakes"
    }

    notebook_task {
      notebook_path = databricks_notebook.stream_bronze.workspace_path
      base_parameters = {
        source          = "gdacs_disaster_alerts"
        landing_path    = local.stream_landing_path
        checkpoint_root = local.stream_checkpoint_root
      }
    }
  }

  task {
    task_key = "noaa_ocean_buoys"

    depends_on {
      task_key = "gdacs_disaster_alerts"
    }

    notebook_task {
      notebook_path = databricks_notebook.stream_bronze.workspace_path
      base_parameters = {
        source          = "noaa_ocean_buoys"
        landing_path    = local.stream_landing_path
        checkpoint_root = local.stream_checkpoint_root
      }
    }
  }

  task {
    task_key = "usgs_water_gauges"

    depends_on {
      task_key = "noaa_ocean_buoys"
    }

    notebook_task {
      notebook_path = databricks_notebook.stream_bronze.workspace_path
      base_parameters = {
        source          = "usgs_water_gauges"
        landing_path    = local.stream_landing_path
        checkpoint_root = local.stream_checkpoint_root
      }
    }
  }
}
