# ElastiCache for Valkey Serverless (Multi-AZ HA, TLS in-transit & at-rest encryption)
resource "aws_elasticache_serverless_cache" "valkey" {
  name                     = "${var.project_name}-${var.environment}-valkey"
  engine                   = "valkey"
  major_engine_version     = var.major_engine_version
  description              = "Serverless Valkey cache with TLS encryption and Multi-AZ HA"
  subnet_ids               = var.subnet_ids
  security_group_ids       = var.security_group_ids
  kms_key_id               = var.kms_key_id != "" ? var.kms_key_id : null
  snapshot_retention_limit = var.snapshot_retention_limit

  cache_usage_limits {
    data_storage {
      maximum = var.max_data_storage_gb
      unit    = "GB"
    }
    ecpu_per_second {
      maximum = var.max_ecpu_per_second
    }
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-valkey"
    Environment = var.environment
  }
}
