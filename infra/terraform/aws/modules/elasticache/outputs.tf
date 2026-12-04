output "redis_endpoint" {
  description = "The primary endpoint hostname of the Valkey Serverless cache"
  value       = aws_elasticache_serverless_cache.valkey.endpoint[0].address
}

output "redis_port" {
  description = "The port on which Valkey Serverless is listening"
  value       = aws_elasticache_serverless_cache.valkey.endpoint[0].port
}

output "redis_url" {
  description = "Complete TLS-enabled Valkey connection URL (Cluster Mode, DB 0)"
  value       = "rediss://${aws_elasticache_serverless_cache.valkey.endpoint[0].address}:${aws_elasticache_serverless_cache.valkey.endpoint[0].port}"
}
