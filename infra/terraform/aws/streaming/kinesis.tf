# One provisioned stream: the four producers publish the same record shape
# (the envelope) and the split by source happens in Databricks, so there is no
# reason to pay for four shards. Retention of 24 hours bounds replay.
resource "aws_kinesis_stream" "records" {
  name             = local.stream_name
  shard_count      = var.kinesis_shard_count
  retention_period = var.kinesis_retention_hours

  stream_mode_details {
    stream_mode = "PROVISIONED"
  }

  encryption_type = "KMS"
  kms_key_id      = "alias/aws/kinesis"

  tags = merge(var.tags, { Name = local.stream_name })
}
