variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "root_domain" {
  description = "Root domain hosted in Route 53 (e.g. voicesbridgeai.shop)"
  type        = string
}

variable "api_domain" {
  description = "FQDN for the Backend ALB (e.g. api-dev.voicesbridgeai.shop)"
  type        = string
}

variable "cdn_domain" {
  description = "FQDN for the CloudFront distribution (e.g. cdn-dev.voicesbridgeai.shop)"
  type        = string
}
