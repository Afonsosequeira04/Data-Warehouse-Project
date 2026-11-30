# One provisioned stream: the four producers publish the same record shape
# (the envelope) and the split by source happens in Databricks, so there is no
# reason to pay for four shards. Retention of 24 hours bounds replay.
#
# No Kinesis server-side encryption: the records are public hazard data, the
# landing bucket is SSE-S3, and KMS is explicitly not required at project start
# (D-003). The AWS managed `alias/aws/kinesis` key only exists after the service
# has been used once, so depending on it would make the first plan fail in an
# account that never used Kinesis.

resource "aws_kinesis_stream" "records" {
  name             = local.stream_name
  shard_count      = var.kinesis_shard_count
  retention_period = var.kinesis_retention_hours

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }

  tags = merge(var.tags, { Name = local.stream_name })
}
