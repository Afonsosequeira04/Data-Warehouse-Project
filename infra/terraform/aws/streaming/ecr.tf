# Image repository for the producer container.
#
# `force_delete` is deliberate: the repository belongs to the ephemeral
# streaming stack, and a destroy that fails on a non-empty repository would
# leave ECR storage billing after the phase.

resource "aws_ecr_repository" "producers" {
  name                 = local.ecr_repository
  image_tag_mutability = "MUTABLE"
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = merge(var.tags, { Name = local.ecr_repository })
}

resource "aws_ecr_lifecycle_policy" "producers" {
  repository = aws_ecr_repository.producers.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep only the five most recent images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 5
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}
