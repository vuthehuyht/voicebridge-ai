output "alb_dns_name" {
  description = "Public DNS name of Application Load Balancer"
  value       = module.alb.alb_dns_name
}

output "web_app_url" {
  description = "Public URL for Next.js Web Application (Amplify)"
  value       = local.default_app_origin
}

output "backend_api_url" {
  description = "Public REST API base URL"
  value       = local.api_domain != "" ? "https://${local.api_domain}/api/v1" : "${local.has_https ? "https" : "http"}://${module.alb.alb_dns_name}/api/v1"
}

output "backend_ws_url" {
  description = "Public WebSocket Ingest base URL"
  value       = local.api_domain != "" ? "wss://${local.api_domain}/ws/v1" : "${local.has_https ? "wss" : "ws"}://${module.alb.alb_dns_name}/ws/v1"
}

output "rds_endpoint" {
  description = "Production RDS PostgreSQL Multi-AZ endpoint"
  value       = module.rds.endpoint
}

output "redis_endpoint" {
  description = "Production ElastiCache Redis primary endpoint"
  value       = "${module.elasticache.redis_endpoint}:${module.elasticache.redis_port}"
}

output "cloudfront_domain" {
  description = "CloudFront CDN domain for media assets"
  value       = local.cdn_domain != "" ? local.cdn_domain : module.s3_cloudfront.cloudfront_domain_name
}

output "cloudfront_distribution_domain_name" {
  description = "Underlying CloudFront distribution domain name (*.cloudfront.net)"
  value       = module.s3_cloudfront.cloudfront_domain_name
}

output "cognito_user_pool_id" {
  description = "Cognito User Pool ID"
  value       = module.cognito.user_pool_id
}

output "cognito_client_id" {
  description = "Cognito Web Client ID"
  value       = module.cognito.user_pool_client_id
}

output "appsync_endpoint_url" {
  description = "AWS AppSync Events HTTP Endpoint"
  value       = module.appsync.appsync_http_url
}

output "appsync_realtime_url" {
  description = "AWS AppSync Events WebSocket Realtime URL"
  value       = module.appsync.appsync_realtime_url
}

output "kms_key_arn" {
  description = "ARN of KMS Key protecting production database and assets"
  value       = aws_kms_key.prod.arn
}

output "waf_web_acl_arn" {
  description = "ARN of WAFv2 WebACL protecting the ALB"
  value       = module.waf.web_acl_arn
}

output "alerts_sns_topic_arn" {
  description = "SNS Topic ARN for CloudWatch production alarms"
  value       = aws_sns_topic.alerts.arn
}

output "amplify_app_id" {
  description = "Amplify App ID (informational: CI looks the app up by name)"
  value       = module.amplify.app_id
}

output "amplify_default_domain" {
  description = "Amplify default branch domain"
  value       = module.amplify.default_domain
}

output "ses_sender_email" {
  description = "Verified SES sender address used by the backend"
  value       = local.ses_sender_email
}

output "cloudwatch_dashboard_name" {
  description = "CloudWatch observability dashboard name"
  value       = module.observability.cloudwatch_dashboard_name
}
