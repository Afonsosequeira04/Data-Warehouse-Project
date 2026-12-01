# Networking for the Fargate task.
#
# The producers only need outbound access: the four sources, Kinesis, ECR and
# CloudWatch Logs. A task with a public IPv4 in a public subnet costs
# US$0.005/hour; a NAT gateway would cost US$0.045/hour plus US$0.045/GB, which
# is an order of magnitude more (ADR-011). No inbound port is open, and the
# health check is a local command, not an HTTP endpoint.

data "aws_vpc" "default" {
  count   = var.vpc_id == "" ? 1 : 0
  default = true
}

data "aws_subnets" "selected" {
  count = length(var.subnet_ids) == 0 ? 1 : 0

  filter {
    name   = "vpc-id"
    values = [local.vpc_id]
  }
}

locals {
  vpc_id     = var.vpc_id != "" ? var.vpc_id : data.aws_vpc.default[0].id
  subnet_ids = length(var.subnet_ids) > 0 ? var.subnet_ids : data.aws_subnets.selected[0].ids
}

resource "aws_security_group" "producers" {
  name        = "${var.project_name}-streaming-producers-${var.environment}-${var.name_suffix}"
  description = "Outbound-only access for the always-on producer task"
  vpc_id      = local.vpc_id

  egress {
    description = "All outbound traffic over IPv4"
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }

  tags = merge(var.tags, { Name = "${var.project_name}-streaming-producers-${var.environment}" })
}
