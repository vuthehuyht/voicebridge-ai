terraform {
  required_version = ">= 1.5.0"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 5.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
    time = {
      source  = "hashicorp/time"
      version = "~> 0.12"
    }
  }
}

provider "aws" {
  region  = var.aws_region
  profile = var.aws_profile != "" ? var.aws_profile : null

  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

# CloudFront ACM certificates must be provisioned in us-east-1
provider "aws" {
  alias   = "us_east_1"
  region  = "us-east-1"
  profile = var.aws_profile != "" ? var.aws_profile : null

  default_tags {
    tags = {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "Terraform"
    }
  }
}

# 1. AWS KMS Customer Managed Key for Production At-Rest Encryption
resource "aws_kms_key" "prod" {
  description             = "KMS Key for ${var.project_name} Production database and storage encryption"
  deletion_window_in_days = 30
  enable_key_rotation     = true

  tags = {
    Name        = "${var.project_name}-${var.environment}-kms"
    Environment = var.environment
  }
}

resource "aws_kms_alias" "prod" {
  name          = "alias/${var.project_name}-${var.environment}"
  target_key_id = aws_kms_key.prod.key_id
}

# 2. Custom Single-AZ VPC with Multi-AZ DB & Public Subnets
module "vpc" {
  source = "../../modules/vpc"

  project_name = var.project_name
  environment  = var.environment
}

# 3. Security Groups
module "security" {
  source = "../../modules/security"

  project_name = var.project_name
  environment  = var.environment
  vpc_id       = module.vpc.vpc_id
}

# 4. ECR Repositories with Image Scanning on Push
module "ecr" {
  source = "../../modules/ecr"

  project_name = var.project_name
  environment  = var.environment
}

# 5. Production RDS PostgreSQL 16 (Multi-AZ, KMS Encryption, 7-day Backups)
module "rds" {
  source = "../../modules/rds"

  project_name               = var.project_name
  environment                = var.environment
  vpc_id                     = module.vpc.vpc_id
  subnet_ids                 = module.vpc.private_db_subnet_ids
  ingress_security_group_ids = [module.security.ecs_backend_sg_id]
  instance_class             = var.db_instance_class
  multi_az                   = true
  deletion_protection        = true
  backup_retention_period    = 7
  kms_key_id                 = aws_kms_key.prod.arn
}

# 6. Production ElastiCache for Valkey 8 Serverless (Multi-AZ HA)
module "elasticache" {
  source = "../../modules/elasticache"

  project_name        = var.project_name
  environment         = var.environment
  subnet_ids          = module.vpc.private_db_subnet_ids
  security_group_ids  = [module.security.redis_sg_id]
  max_data_storage_gb = 5
  max_ecpu_per_second = 15000
  kms_key_id          = aws_kms_key.prod.arn
}

locals {
  app_domain             = var.root_domain
  api_domain             = var.root_domain != "" ? "api.${var.root_domain}" : ""
  cdn_domain             = var.root_domain != "" ? "cdn.${var.root_domain}" : ""
  alb_acm_arn            = var.root_domain != "" ? module.dns_acm[0].alb_certificate_arn : var.acm_certificate_arn
  cdn_acm_arn            = var.root_domain != "" ? module.dns_acm[0].cloudfront_certificate_arn : ""
  has_https              = var.root_domain != "" || var.acm_certificate_arn != ""
  default_app_origin     = local.app_domain != "" ? "https://${local.app_domain}" : "https://${module.alb.alb_dns_name}"
  effective_cors_origins = length(var.cors_origins) > 0 ? var.cors_origins : [local.default_app_origin]
}

# 7. Route 53 ACM Certificates (ap-southeast-1 for ALB, us-east-1 for CloudFront)
module "dns_acm" {
  count  = var.root_domain != "" ? 1 : 0
  source = "../../modules/dns_acm"

  providers = {
    aws           = aws
    aws.us_east_1 = aws.us_east_1
  }

  project_name = var.project_name
  environment  = var.environment
  root_domain  = var.root_domain
  api_domain   = local.api_domain
  cdn_domain   = local.cdn_domain
}

# 8. S3 Media Bucket + CloudFront CDN (OAC & Lifecycle)
module "s3_cloudfront" {
  source = "../../modules/s3_cloudfront"

  project_name        = var.project_name
  environment         = var.environment
  custom_domain       = local.cdn_domain
  acm_certificate_arn = local.cdn_acm_arn
  cors_origins        = local.effective_cors_origins
}

# 9. Amazon Cognito User Pool for Host Auth (after ALB/domain locals above)

module "cognito" {
  source = "../../modules/cognito"

  project_name  = var.project_name
  environment   = var.environment
  callback_urls = ["${local.default_app_origin}/api/auth/callback"]
  logout_urls   = ["${local.default_app_origin}/login"]
}

# 11. AWS AppSync Events WebSocket API for Subtitle Fan-out
module "appsync" {
  source = "../../modules/appsync"

  project_name = var.project_name
  environment  = var.environment
}

# 12. Runtime Secrets stored in Secrets Manager (encrypted with Prod KMS CMK)
resource "random_password" "jwt_secret" {
  length  = 48
  special = false
}

resource "random_password" "email_hash_pepper" {
  length  = 48
  special = false
}

# Single JSON secret per env: Secrets Manager bills $0.40/secret/month, so all runtime
# secrets share one secret and ECS injects each key individually.
locals {
  has_stripe_secret_key      = nonsensitive(var.stripe_secret_key != "")
  has_stripe_webhook_secret  = nonsensitive(var.stripe_webhook_secret != "")
  has_vietqr_webhook_api_key = nonsensitive(var.vietqr_webhook_api_key != "")
  has_vietqr_webhook_secret  = nonsensitive(var.vietqr_webhook_secret != "")

  # Optional keys are only added when set so ECS never injects an empty value.
  app_secret_keys = concat(
    ["DATABASE_URL", "JWT_SECRET_KEY", "EMAIL_HASH_PEPPER"],
    local.has_stripe_secret_key ? ["STRIPE_SECRET_KEY"] : [],
    local.has_stripe_webhook_secret ? ["STRIPE_WEBHOOK_SECRET"] : [],
    local.has_vietqr_webhook_api_key ? ["VIETQR_WEBHOOK_API_KEY"] : [],
    local.has_vietqr_webhook_secret ? ["VIETQR_WEBHOOK_SECRET"] : []
  )

  app_secrets = merge(
    {
      DATABASE_URL      = module.rds.database_url
      JWT_SECRET_KEY    = random_password.jwt_secret.result
      EMAIL_HASH_PEPPER = random_password.email_hash_pepper.result
    },
    local.has_stripe_secret_key ? { STRIPE_SECRET_KEY = var.stripe_secret_key } : {},
    local.has_stripe_webhook_secret ? { STRIPE_WEBHOOK_SECRET = var.stripe_webhook_secret } : {},
    local.has_vietqr_webhook_api_key ? { VIETQR_WEBHOOK_API_KEY = var.vietqr_webhook_api_key } : {},
    local.has_vietqr_webhook_secret ? { VIETQR_WEBHOOK_SECRET = var.vietqr_webhook_secret } : {}
  )
}

# The Azure Speech key is written to this secret by `make deploy-<env>` (aws secretsmanager
# put-secret-value), never by Terraform, so it stays out of the AWS state file. Only metadata is read.
data "aws_secretsmanager_secret" "azure_speech" {
  count = var.azure_speech_secret_name != "" ? 1 : 0
  name  = var.azure_speech_secret_name
}

locals {
  azure_speech_secret_arns = data.aws_secretsmanager_secret.azure_speech[*].arn
}

resource "aws_secretsmanager_secret" "app" {
  name                    = "${var.project_name}-${var.environment}-app-secrets"
  description             = "Backend runtime secrets (JSON: ${join(", ", local.app_secret_keys)})"
  recovery_window_in_days = 7
  kms_key_id              = aws_kms_key.prod.arn
}

resource "aws_secretsmanager_secret_version" "app" {
  secret_id     = aws_secretsmanager_secret.app.id
  secret_string = jsonencode(local.app_secrets)
}
# 13. IAM Execution & Backend Task Roles
module "iam" {
  source = "../../modules/iam"

  project_name          = var.project_name
  environment           = var.environment
  s3_bucket_arn         = module.s3_cloudfront.bucket_arn
  appsync_api_arn       = module.appsync.api_arn
  secret_arns           = concat([aws_secretsmanager_secret.app.arn], local.azure_speech_secret_arns)
  kms_key_arn           = aws_kms_key.prod.arn
  cognito_user_pool_arn = module.cognito.user_pool_arn
  ses_sender_email      = local.ses_sender_email
}

# 14. Application Load Balancer (Backend FastAPI REST + WebSocket Ingest)
module "alb" {
  source = "../../modules/alb"

  project_name        = var.project_name
  environment         = var.environment
  vpc_id              = module.vpc.vpc_id
  public_subnet_ids   = module.vpc.public_subnet_ids
  security_group_id   = module.security.alb_sg_id
  acm_certificate_arn = local.alb_acm_arn
  enable_https        = local.has_https
}

# Transactional email (OTP, password reset, receipts) via Amazon SES with DKIM/SPF/DMARC.
module "ses" {
  count  = var.root_domain != "" ? 1 : 0
  source = "../../modules/ses"

  project_name             = var.project_name
  environment              = var.environment
  mail_domain              = var.root_domain
  route53_zone_id          = module.dns_acm[0].zone_id
  sandbox_recipient_emails = var.ses_sandbox_recipient_emails
}

locals {
  ses_sender_email = var.root_domain != "" ? module.ses[0].sender_email : ""
}

# Frontend: AWS Amplify Hosting (static Next.js export, no Git connection). Releases are uploaded by deploy.yml.
module "amplify" {
  source = "../../modules/amplify"

  project_name           = var.project_name
  environment            = var.environment
  api_base_url           = local.api_domain != "" ? "https://${local.api_domain}" : "${local.has_https ? "https" : "http"}://${module.alb.alb_dns_name}"
  stripe_publishable_key = var.stripe_publishable_key
  cdn_base_url           = "https://${local.cdn_domain != "" ? local.cdn_domain : module.s3_cloudfront.cloudfront_domain_name}"
  media_upload_origin    = "https://${module.s3_cloudfront.bucket_name}.s3.${var.aws_region}.amazonaws.com"
  custom_domain          = local.app_domain
  sub_domain_prefixes    = ["", "www"]
  support_email          = var.root_domain != "" ? "support@${local.app_domain}" : ""
}

# 15. Route 53 Alias Records for Backend ALB & CloudFront CDN
resource "aws_route53_record" "api_a" {
  count   = var.root_domain != "" ? 1 : 0
  zone_id = module.dns_acm[0].zone_id
  name    = local.api_domain
  type    = "A"

  alias {
    name                   = module.alb.alb_dns_name
    zone_id                = module.alb.alb_zone_id
    evaluate_target_health = true
  }
}

resource "aws_route53_record" "api_aaaa" {
  count   = var.root_domain != "" ? 1 : 0
  zone_id = module.dns_acm[0].zone_id
  name    = local.api_domain
  type    = "AAAA"

  alias {
    name                   = module.alb.alb_dns_name
    zone_id                = module.alb.alb_zone_id
    evaluate_target_health = true
  }
}

resource "aws_route53_record" "cdn_a" {
  count   = var.root_domain != "" ? 1 : 0
  zone_id = module.dns_acm[0].zone_id
  name    = local.cdn_domain
  type    = "A"

  alias {
    name                   = module.s3_cloudfront.cloudfront_domain_name
    zone_id                = module.s3_cloudfront.cloudfront_hosted_zone_id
    evaluate_target_health = false
  }
}

resource "aws_route53_record" "cdn_aaaa" {
  count   = var.root_domain != "" ? 1 : 0
  zone_id = module.dns_acm[0].zone_id
  name    = local.cdn_domain
  type    = "AAAA"

  alias {
    name                   = module.s3_cloudfront.cloudfront_domain_name
    zone_id                = module.s3_cloudfront.cloudfront_hosted_zone_id
    evaluate_target_health = false
  }
}

# 16. AWS WAFv2 WebACL Protection for Production ALB
module "waf" {
  source = "../../modules/waf"

  project_name        = var.project_name
  environment         = var.environment
  alb_arn             = module.alb.alb_arn
  rate_limit_per_5min = 2000
}

# 17. Production ECS Fargate Cluster & Backend Service (Frontend hosted on AWS Amplify)
module "ecs" {
  source = "../../modules/ecs"

  project_name             = var.project_name
  environment              = var.environment
  aws_region               = var.aws_region
  private_subnet_ids       = module.vpc.private_compute_subnet_ids
  ecs_backend_sg_id        = module.security.ecs_backend_sg_id
  backend_target_group_arn = module.alb.backend_target_group_arn
  execution_role_arn       = module.iam.execution_role_arn
  backend_task_role_arn    = module.iam.backend_task_role_arn
  backend_image            = "${module.ecr.backend_repository_url}:${var.backend_image_tag}"
  redis_url                = module.elasticache.redis_url
  s3_bucket_name           = module.s3_cloudfront.bucket_name
  appsync_endpoint_url     = module.appsync.appsync_http_url
  appsync_realtime_url     = module.appsync.appsync_realtime_url
  appsync_api_key          = module.appsync.api_key
  cognito_user_pool_id     = module.cognito.user_pool_id
  cognito_client_id        = module.cognito.user_pool_client_id
  cors_origins             = local.effective_cors_origins
  cookie_secure            = true
  azure_speech_region      = var.azure_speech_region
  azure_speech_endpoint    = var.azure_speech_endpoint
  app_secrets_arn          = aws_secretsmanager_secret.app.arn
  frontend_base_url        = local.default_app_origin
  app_secret_keys          = local.app_secret_keys
  extra_secrets            = [for arn in local.azure_speech_secret_arns : { name = "AZURE_SPEECH_KEY", valueFrom = arn }]
  backend_desired_count    = var.backend_desired_count
  backend_cpu              = "1024"
  backend_memory           = "2048"
  ses_sender_email         = local.ses_sender_email
  bedrock_model_id         = var.bedrock_model_id
  bedrock_region           = var.bedrock_region
  vietqr_bank_bin          = var.vietqr_bank_bin
  vietqr_bank_name         = var.vietqr_bank_name
  vietqr_account_number    = var.vietqr_account_number
  vietqr_account_name      = var.vietqr_account_name
  trusted_proxy_cidrs      = module.vpc.vpc_cidr_block
}

# 14. ECS Backend Auto-scaling Target & CPU Tracking Policy
resource "aws_appautoscaling_target" "backend_scaling" {
  max_capacity       = 10
  min_capacity       = var.backend_desired_count
  resource_id        = "service/${var.project_name}-${var.environment}-cluster/${module.ecs.backend_service_name}"
  scalable_dimension = "ecs:service:DesiredCount"
  service_namespace  = "ecs"
}

resource "aws_appautoscaling_policy" "backend_cpu_scaling" {
  name               = "${var.project_name}-${var.environment}-backend-cpu-scaling"
  policy_type        = "TargetTrackingScaling"
  resource_id        = aws_appautoscaling_target.backend_scaling.resource_id
  scalable_dimension = aws_appautoscaling_target.backend_scaling.scalable_dimension
  service_namespace  = aws_appautoscaling_target.backend_scaling.service_namespace

  target_tracking_scaling_policy_configuration {
    predefined_metric_specification {
      predefined_metric_type = "ECSServiceAverageCPUUtilization"
    }
    target_value       = 70.0
    scale_in_cooldown  = 300
    scale_out_cooldown = 60
  }
}

# 15. Production Monitoring, CloudWatch Alarms & SNS Alert Topic
resource "aws_sns_topic" "alerts" {
  name = "${var.project_name}-${var.environment}-alerts"

  tags = {
    Name        = "${var.project_name}-${var.environment}-alerts"
    Environment = var.environment
  }
}

resource "aws_sns_topic_subscription" "email_alert" {
  count     = var.alert_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.alerts.arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_cloudwatch_metric_alarm" "backend_cpu_high" {
  alarm_name          = "${var.project_name}-${var.environment}-backend-cpu-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 2
  metric_name         = "CPUUtilization"
  namespace           = "AWS/ECS"
  period              = 60
  statistic           = "Average"
  threshold           = 85
  alarm_description   = "Alarm when ECS Backend CPU utilization exceeds 85% for 2 minutes"
  alarm_actions       = [aws_sns_topic.alerts.arn]

  dimensions = {
    ClusterName = "${var.project_name}-${var.environment}-cluster"
    ServiceName = module.ecs.backend_service_name
  }
}

# 16. CloudWatch Observability Dashboard & Pipeline Alarms (FR-603)
module "observability" {
  source = "../../modules/observability"

  project_name                    = var.project_name
  environment                     = var.environment
  app_env                         = "production"
  aws_region                      = var.aws_region
  create_sns_topic                = false
  sns_topic_arn                   = aws_sns_topic.alerts.arn
  slack_webhook_url               = var.slack_webhook_url
  alb_arn_suffix                  = module.alb.alb_arn_suffix
  backend_target_group_arn_suffix = module.alb.backend_target_group_arn_suffix
  ecs_cluster_name                = module.ecs.cluster_name
  ecs_backend_service_name        = module.ecs.backend_service_name
}
