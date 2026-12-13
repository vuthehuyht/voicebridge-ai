variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "voicebridgeai"
}

variable "aws_region" {
  description = "AWS deployment region"
  type        = string
  default     = "ap-southeast-1"
}

variable "private_subnet_ids" {
  description = "Private compute subnets for ECS tasks (AZ-a only to guarantee $0 cross-AZ transfer)"
  type        = list(string)
}

variable "ecs_backend_sg_id" {
  description = "Security Group ID of ECS Backend service"
  type        = string
}

variable "backend_target_group_arn" {
  description = "Target group ARN for Backend API and WebSocket"
  type        = string
}

variable "execution_role_arn" {
  description = "Task Execution Role ARN"
  type        = string
}

variable "backend_task_role_arn" {
  description = "Backend Task Role ARN"
  type        = string
}

variable "backend_image" {
  description = "ECR image URI for backend container"
  type        = string
}

variable "redis_url" {
  description = "Redis connection endpoint URL"
  type        = string
}

variable "s3_bucket_name" {
  description = "Name of the S3 media bucket"
  type        = string
}

variable "appsync_endpoint_url" {
  description = "AppSync Events HTTP Publish Base Endpoint"
  type        = string
  default     = ""
}

variable "appsync_realtime_url" {
  description = "AppSync Events WebSocket Realtime URL"
  type        = string
  default     = ""
}

variable "appsync_api_key" {
  description = "Subscribe-only API key for AppSync Events listener connections"
  type        = string
  default     = ""
  sensitive   = true
}

variable "cognito_user_pool_id" {
  description = "Cognito User Pool ID for host authentication"
  type        = string
}

variable "cognito_client_id" {
  description = "Cognito App Client ID for host authentication"
  type        = string
}

variable "cors_origins" {
  description = "Explicit allowed CORS origins for the backend API"
  type        = list(string)
}

variable "cookie_secure" {
  description = "Whether backend auth cookies require HTTPS (Secure flag)"
  type        = bool
  default     = true
}

variable "azure_speech_region" {
  description = "Azure AI Speech region injected as AZURE_SPEECH_REGION (empty disables)"
  type        = string
  default     = ""
}

variable "azure_speech_endpoint" {
  description = "Azure AI Speech endpoint injected as AZURE_SPEECH_ENDPOINT (empty disables)"
  type        = string
  default     = ""
}

variable "backend_desired_count" {
  description = "Desired number of tasks for Backend service (defaults to 0 for initial bootstrap before ECR push)"
  type        = number
  default     = 0
}

variable "backend_cpu" {
  description = "Fargate task vCPU units (1024 = 1 vCPU); must be a valid Fargate cpu/memory combination"
  type        = string
  default     = "1024"
}

variable "backend_memory" {
  description = "Fargate task memory in MiB; must be a valid Fargate cpu/memory combination for backend_cpu"
  type        = string
  default     = "2048"
}

variable "app_secrets_arn" {
  description = "ARN of the per-env JSON secret holding all backend runtime secrets"
  type        = string
}

variable "app_secret_keys" {
  description = "JSON keys of app_secrets_arn injected as same-named env vars (must be known at plan time)"
  type        = list(string)
}

variable "frontend_base_url" {
  description = "Public frontend origin used for Stripe Checkout success/cancel redirects (e.g. https://dev.example.com)"
  type        = string
}

variable "ses_sender_email" {
  description = "Verified SES sender address injected as SES_SENDER_EMAIL; empty keeps the app default"
  type        = string
  default     = ""
}

variable "bedrock_model_id" {
  description = "Bedrock model or inference profile ID injected as BEDROCK_MODEL_ID; empty keeps the app default"
  type        = string
  default     = ""
}

variable "vietqr_bank_bin" {
  description = "Receiving bank NAPAS BIN code injected as VIETQR_BANK_BIN (empty keeps app default)"
  type        = string
  default     = ""
}

variable "vietqr_bank_name" {
  description = "Receiving bank name injected as VIETQR_BANK_NAME (empty keeps app default)"
  type        = string
  default     = ""
}

variable "vietqr_account_number" {
  description = "Receiving bank account number injected as VIETQR_ACCOUNT_NUMBER"
  type        = string
  default     = ""
}

variable "vietqr_account_name" {
  description = "Receiving bank account holder name injected as VIETQR_ACCOUNT_NAME"
  type        = string
  default     = ""
}

variable "bedrock_region" {
  description = "Optional AWS region override for Bedrock injected as BEDROCK_REGION; empty falls back to AWS_REGION"
  type        = string
  default     = ""
}

variable "trusted_proxy_cidrs" {
  description = "Comma-separated CIDRs allowed to set X-Forwarded-* headers (the VPC CIDR where the ALB runs)"
  type        = string
}

variable "cpu_architecture" {
  description = "Fargate CPU architecture (ARM64 or X86_64)"
  type        = string
  default     = "ARM64"
}

variable "use_fargate_spot" {
  description = "Use FARGATE_SPOT capacity provider for cost optimization in non-prod"
  type        = bool
  default     = false
}

variable "extra_secrets" {
  description = "Standalone Secrets Manager secrets (plain-string value) injected as env vars; kept out of Terraform state because their value is written outside Terraform"
  type        = list(object({ name = string, valueFrom = string }))
  default     = []
}
