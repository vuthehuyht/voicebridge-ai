# ECR Repository for Backend (FastAPI + uvloop)
resource "aws_ecr_repository" "backend" {
  # Env-scoped name so dev and prod can share one AWS account without colliding.
  name = "${var.project_name}/${var.environment}/backend"
  # Immutable sha-<7> tags guarantee a deployed tag always maps to the same image.
  image_tag_mutability = "IMMUTABLE"
  force_delete         = var.environment != "prod"

  image_scanning_configuration {
    scan_on_push = true
  }

  tags = {
    Name        = "${var.project_name}-backend-ecr"
    Environment = var.environment
  }
}

# Shared Lifecycle Policy (Keep last N images to prevent storage bloat)
locals {
  lifecycle_policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Keep last ${var.max_image_count} images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = var.max_image_count
        }
        action = {
          type = "expire"
        }
      }
    ]
  })
}

resource "aws_ecr_lifecycle_policy" "backend" {
  repository = aws_ecr_repository.backend.name
  policy     = local.lifecycle_policy
}
