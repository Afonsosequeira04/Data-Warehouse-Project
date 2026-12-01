resource "aws_budgets_budget" "main" {
  name         = var.budget_name
  budget_type  = "COST"
  limit_amount = var.budget_limit_amount
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name   = "LinkedAccount"
    values = [data.aws_caller_identity.current.account_id]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 50
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  # Import command: terraform import aws_budgets_budget.main <account_id>:<budget_name>
  # After import, plan will show no changes to notifications if they already match.
}

# Streaming cost guardrail (ADR-011). Separate from the account-wide budget above, which counts the whole
# account including streaming. This one only tracks the services the streaming stack can bill: Kinesis,
# Firehose, ECS Fargate, ECR, CloudWatch Logs and the network charges of the task (public IPv4 or NAT), all
# reported under Amazon Virtual Private Cloud.
#
# Service names were checked on 2026-11-30 against the `servicename` attribute of the AWS Price List API
# (AmazonKinesis, AmazonKinesisFirehose, AmazonECS, AmazonECR, AmazonCloudWatch, AmazonVPC) and against the
# Cost Explorer SERVICE dimension values this account already reports (AmazonCloudWatch,
# Amazon Virtual Private Cloud). Cost Explorer still uses some legacy display names, so where the two
# sources can disagree both spellings are listed: an unmatched value is inert, a missing one undercounts.
# Reconcile the first month against Cost Explorer (runbook).
#
# Budgets without actions are free of charge. There are no budget actions here on purpose: the alert only
# notifies, it never stops or denies a resource.
resource "aws_budgets_budget" "streaming" {
  name         = "streaming-cost-guardrail"
  budget_type  = "COST"
  limit_amount = var.streaming_budget_limit_amount
  limit_unit   = "USD"
  time_unit    = "MONTHLY"

  cost_filter {
    name = "Service"
    values = [
      "Amazon Kinesis",
      "Amazon Kinesis Firehose",
      "Amazon Data Firehose",
      "Amazon Elastic Container Service",
      "Amazon EC2 Container Registry (ECR)",
      "Amazon Elastic Container Registry",
      "AmazonCloudWatch",
      "Amazon Virtual Private Cloud",
    ]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 50
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 80
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "ACTUAL"
    subscriber_email_addresses = [var.budget_notification_email]
  }

  notification {
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    notification_type          = "FORECASTED"
    subscriber_email_addresses = [var.budget_notification_email]
  }
}
