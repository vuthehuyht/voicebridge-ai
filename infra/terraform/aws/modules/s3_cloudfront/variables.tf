variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "custom_domain" {
  description = "Optional custom domain alias for CloudFront distribution (e.g. cdn.voicesbridgeai.shop)"
  type        = string
  default     = ""
}

variable "acm_certificate_arn" {
  description = "Optional us-east-1 ACM certificate ARN for CloudFront custom domain"
  type        = string
  default     = ""
}
