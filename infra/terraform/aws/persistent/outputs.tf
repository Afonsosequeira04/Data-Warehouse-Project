output "raw_bucket_name" {
  description = "Name of the raw data S3 bucket"
  value       = aws_s3_bucket.raw.id
}

output "raw_bucket_arn" {
  description = "ARN of the raw data S3 bucket"
  value       = aws_s3_bucket.raw.arn
}

output "dag_bucket_name" {
  description = "Name of the MWAA DAG S3 bucket"
  value       = aws_s3_bucket.dag.id
}

output "dag_bucket_arn" {
  description = "ARN of the MWAA DAG S3 bucket"
  value       = aws_s3_bucket.dag.arn
}

output "uc_managed_bucket_name" {
  description = "Name of the Unity Catalog managed storage S3 bucket"
  value       = aws_s3_bucket.uc_managed.id
}

output "uc_managed_bucket_arn" {
  description = "ARN of the Unity Catalog managed storage S3 bucket"
  value       = aws_s3_bucket.uc_managed.arn
}

output "mwaa_execution_role_arn" {
  description = "ARN of the MWAA execution role"
  value       = aws_iam_role.mwaa_execution.arn
}

output "macro_watchlist_db_secret_arn" {
  description = "ARN of the Supabase macro_watchlist_db secret"
  value       = aws_secretsmanager_secret.macro_watchlist_db.arn
}

output "databricks_secret_arn" {
  description = "ARN of the Databricks secret"
  value       = aws_secretsmanager_secret.databricks.arn
}

output "firms_secret_arn" {
  description = "ARN of the NASA FIRMS secret"
  value       = aws_secretsmanager_secret.firms.arn
}

output "budget_name" {
  description = "Name of the AWS Budget"
  value       = aws_budgets_budget.main.name
}

output "aws_account_id" {
  description = "AWS Account ID"
  value       = data.aws_caller_identity.current.account_id
}

output "aws_region" {
  description = "AWS Region"
  value       = var.aws_region
}

output "quarantine_bucket_name" {
  description = "Name of the S3 bucket that holds records rejected by the streaming producers"
  value       = aws_s3_bucket.quarantine.id
}

output "quarantine_bucket_arn" {
  description = "ARN of the S3 quarantine bucket"
  value       = aws_s3_bucket.quarantine.arn
}
