variable "aws_region" {
  description = "AWS deployment region"
  type        = string
  default     = "ap-southeast-1"
}

variable "aws_profile" {
  description = "AWS CLI profile name"
  type        = string
  default     = ""
}

variable "environment" {
  description = "Deployment environment name"
  type        = string
  default     = "prod"
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "db_instance_class" {
  description = "Production RDS PostgreSQL instance class"
  type        = string
  default     = "db.t4g.small"
}

variable "backend_desired_count" {
  description = "Desired number of ECS tasks for Backend service"
  type        = number
  default     = 2
}

variable "alert_email" {
  description = "Optional email address to subscribe to CloudWatch production alarms via SNS"
  type        = string
  default     = ""
}

variable "backend_image_tag" {
  description = "Immutable ECR image tag or digest for the Backend container"
  type        = string
  default     = "v0.1.0"

  validation {
    condition     = trimspace(var.backend_image_tag) != "" && trimspace(var.backend_image_tag) != "latest"
    error_message = "backend_image_tag must be an immutable tag or digest, never 'latest'."
  }
}

variable "root_domain" {
  description = "Route 53 Hosted Zone root domain (e.g. voicesbridgeai.shop). Enables ACM + Route 53 for api.<domain>, cdn.<domain>, and Amplify CORS origin <domain>."
  type        = string
  default     = ""
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN fallback when root_domain is empty"
  type        = string
  default     = ""
}

variable "cors_origins" {
  description = "Explicit allowed CORS origins for production backend (defaults to https://<app_domain or alb_dns>)"
  type        = list(string)
  default     = []
}

variable "azure_speech_key" {
  description = "Azure AI Speech primary key passed from azure/environments/<env> output"
  type        = string
  default     = ""
  sensitive   = true
}

variable "azure_speech_region" {
  description = "Azure AI Speech region (e.g. southeastasia)"
  type        = string
  default     = ""
}

variable "azure_speech_endpoint" {
  description = "Azure AI Speech Cognitive Services endpoint URL"
  type        = string
  default     = ""
}

variable "github_repository_url" {
  description = "GitHub repository connected to AWS Amplify"
  type        = string
  default     = "https://github.com/vuthehuyht/ws-translation-realtime"
}

variable "amplify_github_access_token" {
  description = "GitHub token Amplify uses to clone the repo; only required when Terraform creates a new Amplify app"
  type        = string
  default     = ""
  sensitive   = true
}

variable "stripe_publishable_key" {
  description = "Stripe publishable key baked into the frontend build (pk_test_ for dev, pk_live_ for prod)"
  type        = string
  default     = ""
}

variable "stripe_secret_key" {
  description = "Stripe secret key (sk_test_ for dev, sk_live_ for prod). Set via TF_VAR_stripe_secret_key; empty makes payment endpoints return 503"
  type        = string
  default     = ""
  sensitive   = true
}

variable "stripe_webhook_secret" {
  description = "Stripe webhook signing secret (whsec_) for /api/v1/webhooks/payment/stripe. Set via TF_VAR_stripe_webhook_secret"
  type        = string
  default     = ""
  sensitive   = true
}

variable "ses_sandbox_recipient_emails" {
  description = "Recipient addresses to verify while SES is in sandbox (set in the gitignored terraform.tfvars, not in code)"
  type        = list(string)
  default     = []
}
