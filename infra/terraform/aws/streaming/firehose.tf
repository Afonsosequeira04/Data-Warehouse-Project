# Kinesis -> Firehose -> one S3 landing prefix (ADR-013).
#
# No dynamic partitioning and therefore no JQ processor: the source is a field
# inside the record, and the four Auto Loader streams filter on it. That keeps
# the delivery cost to the per-GB charge and removes the per-object and
# per-JQ-hour charges, whose metering at this volume is not fully documented.
#
# The buffer is the documented minimum without dynamic partitioning: 60 seconds
# and 1 MiB. At roughly 50 MB/day the interval is what delivers, so an object
# lands about once a minute instead of waiting for a MiB to accumulate.

resource "aws_cloudwatch_log_group" "firehose" {
  name              = local.firehose_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_kinesis_firehose_delivery_stream" "landing" {
  name        = local.firehose_name
  destination = "extended_s3"

  kinesis_source_configuration {
    kinesis_stream_arn = aws_kinesis_stream.records.arn
    role_arn           = aws_iam_role.firehose.arn
  }

  extended_s3_configuration {
    role_arn   = aws_iam_role.firehose.arn
    bucket_arn = aws_s3_bucket.landing.arn

    prefix              = local.landing_prefix
    error_output_prefix = local.landing_error_prefix

    buffering_size     = var.firehose_buffer_size_mb
    buffering_interval = var.firehose_buffer_interval_seconds
    compression_format = "UNCOMPRESSED"

    cloudwatch_logging_options {
      enabled         = true
      log_group_name  = aws_cloudwatch_log_group.firehose.name
      log_stream_name = "S3Delivery"
    }
  }
}
