variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "voicebridgeai"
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

variable "cors_origins" {
  description = "Browser origins allowed to read CDN objects and upload via presigned URLs (S3 CORS). Never use \"*\"."
  type        = list(string)
  default     = ["http://localhost:3000"]

  validation {
    condition     = !contains(var.cors_origins, "*")
    error_message = "cors_origins must list explicit origins; a wildcard would let any site use presigned uploads."
  }
}
