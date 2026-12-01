variable "aws_region" {
  description = "AWS region for all resources"
  type        = string
  default     = "us-east-2"
}

variable "aws_profile" {
  description = "AWS CLI profile to use for authentication"
  type        = string
  default     = "dwh"
}

variable "project_name" {
  description = "Project name used for naming and tagging resources"
  type        = string
  default     = "cloud-data-platform"
}

variable "environment" {
  description = "Environment name (dev, prod, etc.)"
  type        = string
  default     = "dev"
}

variable "name_suffix" {
  description = "Unique suffix for globally unique bucket names (e.g., random string or account ID)"
  type        = string
}

variable "raw_bucket_name" {
  description = "Name of the S3 bucket for immutable raw data"
  type        = string
  default     = "dwh-raw-data"
}

variable "dag_bucket_name" {
  description = "Name of the S3 bucket for MWAA DAGs and requirements"
  type        = string
  default     = "dwh-mwaa-dags"
}

variable "state_bucket_name" {
  description = "Name of the S3 bucket for Terraform state"
  type        = string
  default     = "dwh-terraform-state"
}

variable "budget_name" {
  description = "Name of the existing AWS Budget to import"
  type        = string
}

variable "budget_limit_amount" {
  description = "Monthly budget limit in USD"
  type        = number
  default     = 10
}

variable "budget_notification_email" {
  description = "Email address for budget notifications"
  type        = string
}

variable "streaming_budget_limit_amount" {
  description = "Provisional monthly USD limit for the streaming cost guardrail (ADR-011); not the platform ceiling"
  type        = number
  default     = 6
}

variable "quarantine_retention_days" {
  description = <<-EOT
    Days a quarantined record is kept before S3 expires it. Quarantine is
    evidence for diagnosing a bad payload, so it outlives the streaming stack,
    but it does not need to be permanent: 90 days covers a debugging window
    without keeping every rejected record forever.
  EOT
  type        = number
  default     = 90

  validation {
    condition     = var.quarantine_retention_days >= 1
    error_message = "The quarantine retention must be at least one day."
  }
}

variable "tags" {
  description = "Common tags applied to all resources"
  type        = map(string)
  default = {
    project     = "cloud-data-platform"
    stack       = "persistent"
    environment = "dev"
    managed_by  = "terraform"
  }
}