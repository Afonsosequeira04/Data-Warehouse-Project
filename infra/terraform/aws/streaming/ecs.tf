# One Fargate task running the four producers (ADR-010).
#
# Sizing is the minimum Fargate allows (0.25 vCPU, 0.5 GB) and is measured
# before it is raised. The task runs in a public subnet with a public IPv4
# rather than behind a NAT gateway: the egress cost difference is roughly an
# order of magnitude at this volume.

resource "aws_cloudwatch_log_group" "producers" {
  name              = local.producers_log_group
  retention_in_days = var.log_retention_days
}

resource "aws_ecs_cluster" "streaming" {
  name = local.ecs_cluster_name

  setting {
    name  = "containerInsights"
    value = "disabled"
  }

  tags = merge(var.tags, { Name = local.ecs_cluster_name })
}

resource "aws_ecs_task_definition" "producers" {
  family                   = local.task_family
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = var.task_cpu
  memory                   = var.task_memory
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "X86_64"
  }

  container_definitions = jsonencode([
    {
      name      = "producers"
      image     = "${aws_ecr_repository.producers.repository_url}:${var.image_tag}"
      essential = true

      # Long enough for SIGTERM to stop the loops between polls and flush.
      stopTimeout = 30

      environment = [
        { name = "KINESIS_STREAM_NAME", value = local.stream_name },
        { name = "QUARANTINE_BUCKET", value = local.quarantine_bucket },
        { name = "HEALTH_FILE", value = "/tmp/producers-health.json" },
        { name = "HEALTH_EXPECTED_SOURCES", value = join(",", local.sources) },
        { name = "HEALTH_MAX_SILENCE_SECONDS", value = "900" },
        { name = "LOG_LEVEL", value = "INFO" },
        { name = "PYTHONUNBUFFERED", value = "1" },
      ]

      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.producers.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "producers"
        }
      }

      # Liveness, not readiness: the command reads the file the producer
      # process keeps refreshing and fails when a source stopped cycling or the
      # process stopped refreshing the file. There is no HTTP endpoint and no
      # inbound port.
      healthCheck = {
        command     = ["CMD-SHELL", "python -m ingestion.streaming.health"]
        interval    = 30
        timeout     = 5
        retries     = 3
        startPeriod = 120
      }
    }
  ])

  tags = merge(var.tags, { Name = local.task_family })
}

resource "aws_ecs_service" "producers" {
  name            = local.ecs_service_name
  cluster         = aws_ecs_cluster.streaming.id
  task_definition = aws_ecs_task_definition.producers.arn
  desired_count   = var.desired_count
  launch_type     = "FARGATE"

  # 0/100 means "stop first, then start": the scheduler may drop to zero healthy
  # tasks, and at most one task may exist, so the old task is stopped before the
  # new one is launched. With one task, the default 200% would briefly run two
  # EMSC consumers on the same WebSocket and duplicate every frame; the price is
  # a short gap (tens of seconds) during a deployment, which is acceptable for a
  # minute-level pipeline.
  #
  # 100/100 would deadlock: minimum healthy percent is rounded up (1 task must
  # stay RUNNING) and maximum percent is rounded down (1 task may exist), so the
  # scheduler can neither stop the old task nor start a new one, and the
  # deployment stalls with a "unable to stop or start tasks" service event.
  deployment_minimum_healthy_percent = 0
  deployment_maximum_percent         = 100

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = local.subnet_ids
    security_groups  = [aws_security_group.producers.id]
    assign_public_ip = true
  }

  lifecycle {
    # Scaling is a runbook action: apply creates the service at
    # var.desired_count (0 by default), then the runbook sets 1 once the image
    # exists, and sets it back to 0 before the destroy.
    ignore_changes = [desired_count]
  }

  tags = merge(var.tags, { Name = local.ecs_service_name })

  depends_on = [
    aws_iam_role_policy.task,
    aws_iam_role_policy_attachment.execution_managed,
  ]
}
