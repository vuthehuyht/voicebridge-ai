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

# 1. Custom Single-AZ VPC in ap-southeast-1a (+ minimal secondary AZ-b subnets for ALB)
module "vpc" {
  source = "../../modules/vpc"

  project_name = var.project_name
  environment  = var.environment
}

# 2. Security Groups with strict chaining (ALB -> ECS -> RDS & Redis)
module "security" {
  source = "../../modules/security"

  project_name = var.project_name
  environment  = var.environment
  vpc_id       = module.vpc.vpc_id
}

# 3. Private ECR Repositories for Docker images
module "ecr" {
  source = "../../modules/ecr"

  project_name = var.project_name
  environment  = var.environment
}

# 4. Amazon RDS PostgreSQL 16 (Single-AZ db.t4g.micro in private DB subnet)
module "rds" {
  source = "../../modules/rds"

  project_name               = var.project_name
  environment                = var.environment
  vpc_id                     = module.vpc.vpc_id
  subnet_ids                 = module.vpc.private_db_subnet_ids
  ingress_security_group_ids = [module.security.ecs_backend_sg_id]
  instance_class             = var.db_instance_class
  multi_az                   = false
  deletion_protection        = false
  backup_retention_period    = 1
}

# 5. ElastiCache for Redis 7 (Single-AZ cache.t4g.micro in ap-southeast-1a)
module "elasticache" {
  source = "../../modules/elasticache"

  project_name       = var.project_name
  environment        = var.environment
  subnet_ids         = module.vpc.private_db_subnet_ids
  security_group_ids = [module.security.redis_sg_id]
  primary_az         = "${var.aws_region}a"
  node_type          = "cache.t4g.micro"
}

locals {
  app_domain             = var.root_domain != "" ? "dev.${var.root_domain}" : ""
  api_domain             = var.root_domain != "" ? "api-dev.${var.root_domain}" : ""
  cdn_domain             = var.root_domain != "" ? "cdn-dev.${var.root_domain}" : ""
  alb_acm_arn            = var.root_domain != "" ? module.dns_acm[0].alb_certificate_arn : var.acm_certificate_arn
  cdn_acm_arn            = var.root_domain != "" ? module.dns_acm[0].cloudfront_certificate_arn : ""
  has_https              = var.root_domain != "" || var.acm_certificate_arn != ""
  default_app_origin     = local.app_domain != "" ? "https://${local.app_domain}" : "${local.has_https ? "https" : "http"}://${module.alb.alb_dns_name}"
  effective_cors_origins = length(var.cors_origins) > 0 ? var.cors_origins : [local.default_app_origin]
}

# 6. Route 53 ACM Certificates (ap-southeast-1 for ALB, us-east-1 for CloudFront)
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

# 7. S3 Media & Transcript Bucket + CloudFront CDN (OAC & 24h/90d lifecycles)
module "s3_cloudfront" {
  source = "../../modules/s3_cloudfront"

  project_name        = var.project_name
  environment         = var.environment
  custom_domain       = local.cdn_domain
  acm_certificate_arn = local.cdn_acm_arn
}

# 7. Amazon Cognito User Pool for Host Authentication
module "cognito" {
  source = "../../modules/cognito"

  project_name  = var.project_name
  environment   = var.environment
  callback_urls = ["${local.default_app_origin}/api/auth/callback"]
  logout_urls   = ["${local.default_app_origin}/login"]
}

# 8. AWS AppSync Events WebSocket API for Realtime Subtitle Fan-out
module "appsync" {
  source = "../../modules/appsync"

  project_name = var.project_name
  environment  = var.environment
}

# 9. Runtime Secrets in Secrets Manager
resource "random_password" "jwt_secret" {
  length  = 48
  special = false
}

resource "aws_secretsmanager_secret" "database_url" {
  name = "${var.project_name}-${var.environment}-database-url"
}

resource "aws_secretsmanager_secret_version" "database_url" {
  secret_id     = aws_secretsmanager_secret.database_url.id
  secret_string = module.rds.database_url
}

resource "aws_secretsmanager_secret" "jwt_secret_key" {
  name = "${var.project_name}-${var.environment}-jwt-secret-key"
}

resource "aws_secretsmanager_secret_version" "jwt_secret_key" {
  secret_id     = aws_secretsmanager_secret.jwt_secret_key.id
  secret_string = random_password.jwt_secret.result
}

resource "aws_secretsmanager_secret" "azure_speech_key" {
  count = nonsensitive(var.azure_speech_key != "") ? 1 : 0
  name  = "${var.project_name}-${var.environment}-azure-speech-key"
}

resource "aws_secretsmanager_secret_version" "azure_speech_key" {
  count         = nonsensitive(var.azure_speech_key != "") ? 1 : 0
  secret_id     = aws_secretsmanager_secret.azure_speech_key[0].id
  secret_string = var.azure_speech_key
}

locals {
  azure_speech_key_secret_arn = length(aws_secretsmanager_secret.azure_speech_key) > 0 ? aws_secretsmanager_secret.azure_speech_key[0].arn : ""
}
# 10. IAM Execution & Backend Task Roles (Transcribe, Translate, Polly, Bedrock, S3, AppSync)
module "iam" {
  source = "../../modules/iam"

  project_name    = var.project_name
  environment     = var.environment
  s3_bucket_arn   = module.s3_cloudfront.bucket_arn
  appsync_api_arn = module.appsync.api_arn
  secret_arns = concat([
    aws_secretsmanager_secret.database_url.arn,
    aws_secretsmanager_secret.jwt_secret_key.arn,
  ], nonsensitive(var.azure_speech_key != "") ? [local.azure_speech_key_secret_arn] : [])
}

# 11. Application Load Balancer (Backend FastAPI REST + WebSocket Ingest)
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

# Frontend: AWS Amplify Hosting (Next.js SSR). Releases are triggered by deploy.yml.
module "amplify" {
  source = "../../modules/amplify"

  project_name           = var.project_name
  environment            = var.environment
  repository_url         = var.github_repository_url
  github_access_token    = var.amplify_github_access_token
  api_base_url           = local.api_domain != "" ? "https://${local.api_domain}" : "${local.has_https ? "https" : "http"}://${module.alb.alb_dns_name}"
  stripe_publishable_key = var.stripe_publishable_key
  custom_domain          = local.app_domain
  sub_domain_prefixes    = [""]
}

# 12. Route 53 Alias Records for Backend ALB & CloudFront CDN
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

# 13. ECS Fargate Cluster & Backend Service (Frontend hosted on AWS Amplify)
module "ecs" {
  source = "../../modules/ecs"

  project_name                = var.project_name
  environment                 = var.environment
  aws_region                  = var.aws_region
  private_subnet_ids          = module.vpc.private_compute_subnet_ids
  ecs_backend_sg_id           = module.security.ecs_backend_sg_id
  backend_target_group_arn    = module.alb.backend_target_group_arn
  execution_role_arn          = module.iam.execution_role_arn
  backend_task_role_arn       = module.iam.backend_task_role_arn
  backend_image               = "${module.ecr.backend_repository_url}:${var.backend_image_tag}"
  redis_url                   = "${module.elasticache.redis_url}/0"
  s3_bucket_name              = module.s3_cloudfront.bucket_name
  appsync_graphql_url         = module.appsync.graphql_url
  cognito_user_pool_id        = module.cognito.user_pool_id
  cognito_client_id           = module.cognito.user_pool_client_id
  cors_origins                = local.effective_cors_origins
  cookie_secure               = local.has_https
  database_url_secret_arn     = aws_secretsmanager_secret.database_url.arn
  jwt_secret_key_secret_arn   = aws_secretsmanager_secret.jwt_secret_key.arn
  azure_speech_region         = var.azure_speech_region
  azure_speech_endpoint       = var.azure_speech_endpoint
  azure_speech_key_secret_arn = local.azure_speech_key_secret_arn
  backend_desired_count       = var.backend_desired_count
}
