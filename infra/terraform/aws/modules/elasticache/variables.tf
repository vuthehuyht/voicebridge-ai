variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "voicebridgeai"
}

variable "subnet_ids" {
  description = "List of private database subnet IDs for ElastiCache Serverless"
  type        = list(string)
}

variable "security_group_ids" {
  description = "Security groups associated with the Valkey Serverless endpoints"
  type        = list(string)
}

variable "major_engine_version" {
  description = "Valkey Serverless major engine version"
  type        = string
  default     = "8"
}

variable "max_data_storage_gb" {
  description = "Maximum data storage limit in GB for Valkey Serverless"
  type        = number
  default     = 1
}

variable "max_ecpu_per_second" {
  description = "Maximum ECPU per second rate limit for Valkey Serverless"
  type        = number
  default     = 5000
}

variable "snapshot_retention_limit" {
  description = "Number of days to retain automatic daily snapshots (0 disables)"
  type        = number
  default     = 0
}

variable "kms_key_id" {
  description = "Optional KMS Key ARN for at-rest encryption (empty uses AWS-managed key)"
  type        = string
  default     = ""
}
