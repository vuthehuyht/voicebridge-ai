output "alb_dns_name" {
  description = "Public entrypoint DNS of the Application Load Balancer"
  value       = module.alb.alb_dns_name
}

output "backend_ecr_repository_url" {
  description = "ECR Repository URL for Backend container image"
  value       = module.ecr.backend_repository_url
}

output "cloudfront_domain_name" {
  description = "CloudFront CDN domain for TTS audio distribution"
  value       = module.s3_cloudfront.cloudfront_domain_name
}

output "s3_media_bucket_name" {
  description = "S3 bucket for media chunks and compiled transcripts"
  value       = module.s3_cloudfront.bucket_name
}

output "redis_endpoint" {
  description = "Internal endpoint for ElastiCache Redis"
  value       = module.elasticache.redis_endpoint
}

output "cognito_user_pool_id" {
  description = "Cognito User Pool ID for Host Auth"
  value       = module.cognito.user_pool_id
}

output "cognito_client_id" {
  description = "Cognito App Client ID"
  value       = module.cognito.user_pool_client_id
}

output "appsync_graphql_url" {
  description = "AppSync Events HTTP Endpoint"
  value       = module.appsync.appsync_http_url
}

output "appsync_realtime_url" {
  description = "AppSync Events Realtime WebSocket Endpoint"
  value       = module.appsync.appsync_realtime_url
}
