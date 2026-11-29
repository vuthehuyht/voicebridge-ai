variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "vpc_id" {
  description = "VPC ID"
  type        = string
}

variable "public_subnet_ids" {
  description = "List of public subnet IDs (at least 2 subnets across 2 AZs)"
  type        = list(string)
}

variable "security_group_id" {
  description = "Security Group ID of the ALB"
  type        = string
}

variable "enable_https" {
  description = "Whether the HTTPS:443 listener is enabled. Must be known at plan time (cannot derive from the ACM ARN)"
  type        = bool
  default     = false
}

variable "acm_certificate_arn" {
  description = "Optional ACM certificate ARN to enable HTTPS:443 and redirect HTTP:80 to HTTPS"
  type        = string
  default     = ""
}
