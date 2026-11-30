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
  description = "Unique suffix shared with the persistent and Databricks stacks (must match)"
  type        = string
}

variable "image_tag" {
  description = "Tag of the producer image in ECR that the task definition runs"
  type        = string
  default     = "latest"
}

variable "desired_count" {
  description = <<-EOT
    Running task count. The default is 0 on purpose: the image has to be built
    and pushed before a task can start, so the runbook applies the stack, pushes
    the image and only then sets this to 1. A stack left at 0 is a stack that
    cannot bill for compute.
  EOT
  type        = number
  default     = 0
}

variable "task_cpu" {
  description = "Fargate task CPU units (256 = 0.25 vCPU, the minimum)"
  type        = number
  default     = 256
}

variable "task_memory" {
  description = "Fargate task memory in MiB"
  type        = number
  default     = 512
}

variable "kinesis_shard_count" {
  description = "Kinesis shard count (Kinesis cost is per shard and hour)"
  type        = number
  default     = 1
}

variable "kinesis_retention_hours" {
  description = "Kinesis retention in hours (24 is the documented minimum and also the replay bound)"
  type        = number
  default     = 24

  validation {
    condition     = var.kinesis_retention_hours >= 24 && var.kinesis_retention_hours <= 8760
    error_message = "Kinesis retention must be between 24 and 8760 hours."
  }
}

variable "firehose_buffer_interval_seconds" {
  description = "Firehose buffer interval in seconds (60 s is the documented minimum without dynamic partitioning)"
  type        = number
  default     = 60

  validation {
    condition     = var.firehose_buffer_interval_seconds >= 60 && var.firehose_buffer_interval_seconds <= 900
    error_message = "The Firehose buffer interval must be between 60 and 900 seconds."
  }
}

variable "firehose_buffer_size_mb" {
  description = "Firehose buffer size in MiB (1 MiB is the documented minimum without dynamic partitioning)"
  type        = number
  default     = 1

  validation {
    condition     = var.firehose_buffer_size_mb >= 1 && var.firehose_buffer_size_mb <= 128
    error_message = "The Firehose buffer size must be between 1 and 128 MiB."
  }
}

variable "landing_retention_days" {
  description = "Days the landing objects are kept before S3 expires them"
  type        = number
  default     = 7

  validation {
    condition     = var.landing_retention_days >= 1
    error_message = "The landing retention must be at least one day."
  }
}

variable "log_retention_days" {
  description = "CloudWatch Logs retention for the producers and the Firehose delivery logs"
  type        = number
  default     = 7
}

variable "vpc_id" {
  description = "VPC for the Fargate task. Empty uses the account's default VPC."
  type        = string
  default     = ""
}

variable "subnet_ids" {
  description = "Subnets for the Fargate task (public, so the task reaches the internet without a NAT gateway). Empty uses every subnet of the VPC."
  type        = list(string)
  default     = []
}

variable "quarantine_bucket_name" {
  description = <<-EOT
    S3 bucket for records the producers reject. It is created by the persistent
    stack (it must survive this stack's destroy); leave empty to derive
    "<project>-quarantine-<name_suffix>", which is the same name that stack uses.
  EOT
  type        = string
  default     = ""
}

variable "tags" {
  description = "Common tags"
  type        = map(string)
  default = {
    project     = "cloud-data-platform"
    stack       = "streaming"
    environment = "dev"
    managed_by  = "terraform"
    phase       = "P4c"
  }
}
