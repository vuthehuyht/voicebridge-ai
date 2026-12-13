# ECS Fargate Cluster
resource "aws_ecs_cluster" "main" {
  name = "${var.project_name}-${var.environment}-cluster"

  setting {
    name  = "containerInsights"
    value = var.environment == "prod" ? "enabled" : "disabled"
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-cluster"
    Environment = var.environment
  }
}

resource "aws_ecs_cluster_capacity_providers" "main" {
  cluster_name = aws_ecs_cluster.main.name

  capacity_providers = ["FARGATE", "FARGATE_SPOT"]
}

# CloudWatch Log Group for Backend Container Logs
resource "aws_cloudwatch_log_group" "backend" {
  name              = "/ecs/${var.project_name}-${var.environment}-backend"
  retention_in_days = var.environment == "prod" ? 30 : 7

  tags = {
    Name        = "${var.project_name}-${var.environment}-backend-logs"
    Environment = var.environment
  }
}

locals {
  # Map infrastructure env name "prod" to backend Settings Literal "production"
  app_env = var.environment == "prod" ? "production" : var.environment

  # All runtime secrets live in ONE JSON secret per env (Secrets Manager bills per secret);
  # ECS injects each key at task start via the "<arn>:<json-key>::" valueFrom syntax.
  backend_secrets = concat(
    [for key in var.app_secret_keys : { name = key, valueFrom = "${var.app_secrets_arn}:${key}::" }],
    var.extra_secrets
  )

  azure_env = concat(
    var.azure_speech_region != "" ? [{ name = "AZURE_SPEECH_REGION", value = var.azure_speech_region }] : [],
    var.azure_speech_endpoint != "" ? [{ name = "AZURE_SPEECH_ENDPOINT", value = var.azure_speech_endpoint }] : []
  )

  vietqr_env = concat(
    var.vietqr_bank_bin != "" ? [{ name = "VIETQR_BANK_BIN", value = var.vietqr_bank_bin }] : [],
    var.vietqr_bank_name != "" ? [{ name = "VIETQR_BANK_NAME", value = var.vietqr_bank_name }] : [],
    var.vietqr_account_number != "" ? [{ name = "VIETQR_ACCOUNT_NUMBER", value = var.vietqr_account_number }] : [],
    var.vietqr_account_name != "" ? [{ name = "VIETQR_ACCOUNT_NAME", value = var.vietqr_account_name }] : []
  )
}

# Backend Task Definition (FastAPI + uvloop, stopTimeout=120)
resource "aws_ecs_task_definition" "backend" {
  family                   = "${var.project_name}-${var.environment}-backend"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE"]
  cpu                      = var.backend_cpu
  memory                   = var.backend_memory
  execution_role_arn       = var.execution_role_arn
  task_role_arn            = var.backend_task_role_arn

  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = var.cpu_architecture
  }

  container_definitions = jsonencode([
    {
      name        = "backend"
      image       = var.backend_image
      essential   = true
      stopTimeout = 120 # 120s graceful handover for WebSockets on SIGTERM
      portMappings = [
        {
          containerPort = 8000
          hostPort      = 8000
          protocol      = "tcp"
        }
      ]
      environment = concat(local.azure_env, local.vietqr_env, [
        { name = "ENV", value = local.app_env },
        { name = "AWS_REGION", value = var.aws_region },
        { name = "AWS_DEFAULT_REGION", value = var.aws_region },
        { name = "REDIS_URL", value = var.redis_url },
        { name = "S3_BUCKET_NAME", value = var.s3_bucket_name },
        { name = "APPSYNC_ENDPOINT_URL", value = var.appsync_endpoint_url },
        { name = "COGNITO_USER_POOL_ID", value = var.cognito_user_pool_id },
        { name = "COGNITO_CLIENT_ID", value = var.cognito_client_id },
        { name = "CORS_ORIGINS", value = jsonencode(var.cors_origins) },
        { name = "COOKIE_SECURE", value = tostring(var.cookie_secure) },
        # Base for Stripe Checkout success/cancel redirects (defaults to localhost otherwise)
        { name = "FRONTEND_BASE_URL", value = var.frontend_base_url },
        # Uvicorn only honours X-Forwarded-For/-Proto from these peers (the ALB nodes live in
        # the VPC), so logs and rate limits see the real client IP instead of the ALB's.
        { name = "FORWARDED_ALLOW_IPS", value = var.trusted_proxy_cidrs }
        ], var.appsync_realtime_url != "" ? [
        { name = "APPSYNC_REALTIME_URL", value = var.appsync_realtime_url }
        ] : [], var.appsync_api_key != "" ? [
        # Subscribe-only listener key returned by POST /api/v1/rooms/join; backend publishes via ECS task IAM SigV4.
        { name = "APPSYNC_API_KEY", value = var.appsync_api_key }
        ] : [], var.ses_sender_email != "" ? [
        # Without this the backend falls back to an undeliverable *.local sender
        { name = "SES_SENDER_EMAIL", value = var.ses_sender_email }
        ] : [], var.bedrock_model_id != "" ? [
        { name = "BEDROCK_MODEL_ID", value = var.bedrock_model_id }
        ] : [], var.bedrock_region != "" ? [
        { name = "BEDROCK_REGION", value = var.bedrock_region }
      ] : [])
      secrets = local.backend_secrets
      logConfiguration = {
        logDriver = "awslogs"
        options = {
          "awslogs-group"         = aws_cloudwatch_log_group.backend.name
          "awslogs-region"        = var.aws_region
          "awslogs-stream-prefix" = "backend"
        }
      }
    }
  ])

  tags = {
    Name        = "${var.project_name}-${var.environment}-backend-task"
    Environment = var.environment
  }
}

# ECS Service: Backend (API + Realtime Audio Ingest)
resource "aws_ecs_service" "backend" {
  name            = "${var.project_name}-${var.environment}-backend-service"
  cluster         = aws_ecs_cluster.main.id
  task_definition = aws_ecs_task_definition.backend.arn
  desired_count   = var.backend_desired_count

  capacity_provider_strategy {
    capacity_provider = var.use_fargate_spot ? "FARGATE_SPOT" : "FARGATE"
    weight            = 1
    base              = 0
  }

  depends_on = [aws_ecs_cluster_capacity_providers.main]

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  network_configuration {
    subnets          = var.private_subnet_ids
    security_groups  = [var.ecs_backend_sg_id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = var.backend_target_group_arn
    container_name   = "backend"
    container_port   = 8000
  }

  # CI (deploy.yml) owns image rollouts by registering new revisions of this family.
  # Without this, every `terraform apply` would roll the service back to var.backend_image.
  lifecycle {
    ignore_changes = [task_definition]
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-backend-service"
    Environment = var.environment
  }
}
