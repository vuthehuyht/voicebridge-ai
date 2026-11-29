variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "dynamodb_table_arns" {
  description = "List of DynamoDB table ARNs allowed for backend CRUD operations (optional)"
  type        = list(string)
  default     = []
}

variable "s3_bucket_arn" {
  description = "ARN of the S3 media and transcript bucket"
  type        = string
}

variable "appsync_api_arn" {
  description = "ARN of the AppSync GraphQL API"
  type        = string
}

variable "secret_arns" {
  description = "List of Secrets Manager ARNs the ECS execution role may read at task startup"
  type        = list(string)
  default     = []
}

variable "kms_key_arn" {
  description = "Optional KMS key ARN used to decrypt Secrets Manager secrets"
  type        = string
  default     = ""
}

variable "cognito_user_pool_arn" {
  description = "ARN of the Cognito user pool the backend administers (AdminGetUser, AdminUserGlobalSignOut)"
  type        = string
}

variable "ses_sender_email" {
  description = "Verified SES sender address the backend may send from; empty disables the SES grant"
  type        = string
  default     = ""
}
