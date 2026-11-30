output "landing_bucket_name" {
  description = "Name of the S3 landing bucket (deterministic; the Databricks external location validates against it)"
  value       = aws_s3_bucket.landing.id
}

output "landing_bucket_arn" {
  description = "ARN of the S3 landing bucket"
  value       = aws_s3_bucket.landing.arn
}

output "kinesis_stream_name" {
  description = "Name of the Kinesis stream the producers publish to"
  value       = aws_kinesis_stream.records.name
}

output "kinesis_stream_arn" {
  description = "ARN of the Kinesis stream"
  value       = aws_kinesis_stream.records.arn
}

output "firehose_delivery_stream_name" {
  description = "Name of the Firehose delivery stream"
  value       = aws_kinesis_firehose_delivery_stream.landing.name
}

output "ecr_repository_url" {
  description = "ECR repository the producer image is pushed to"
  value       = aws_ecr_repository.producers.repository_url
}

output "ecs_cluster_name" {
  description = "ECS cluster name"
  value       = aws_ecs_cluster.streaming.name
}

output "ecs_service_name" {
  description = "ECS service name"
  value       = aws_ecs_service.producers.name
}

output "task_role_arn" {
  description = "ARN of the task role (Kinesis publish and quarantine writes)"
  value       = aws_iam_role.task.arn
}

output "producers_log_group_name" {
  description = "CloudWatch log group with the producer logs"
  value       = aws_cloudwatch_log_group.producers.name
}

output "sources" {
  description = "Sources the runtime starts and the health check expects"
  value       = local.sources
}

output "quarantine_bucket_name" {
  description = "S3 bucket that holds records rejected by the producers (owned by the persistent stack)"
  value       = local.quarantine_bucket
}
