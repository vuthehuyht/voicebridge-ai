variable "project_name" {
  description = "Project prefix for resource naming"
  type        = string
}

variable "environment" {
  description = "Infrastructure environment name (dev, prod)"
  type        = string
}

variable "app_env" {
  description = "Application ENV dimension emitted in CloudWatch EMF (dev, production)"
  type        = string
}

variable "aws_region" {
  description = "AWS region for CloudWatch dashboard widgets"
  type        = string
}

variable "metrics_namespace" {
  description = "CloudWatch custom metrics namespace"
  type        = string
  default     = "VoiceBridgeAI"
}

variable "e2e_latency_p95_threshold_ms" {
  description = "End-to-End P95 latency alarm threshold in milliseconds (FR-603)"
  type        = number
  default     = 1500
}

variable "sns_topic_arn" {
  description = "Optional existing SNS topic ARN for alarm actions (requires create_sns_topic = false)"
  type        = string
  default     = ""
}

variable "create_sns_topic" {
  description = "Whether to create a new SNS alerts topic (set false when passing an existing sns_topic_arn)"
  type        = bool
  default     = true
}

variable "alert_email" {
  description = "Optional email address subscribed to the created SNS alerts topic"
  type        = string
  default     = ""
}

variable "slack_webhook_url" {
  description = "Optional HTTPS webhook URL (e.g. SNS-to-Slack bridge) subscribed to alerts"
  type        = string
  default     = ""
  sensitive   = true
}

variable "alb_arn_suffix" {
  description = "ALB ARN suffix for AWS/ApplicationELB dimensions"
  type        = string
}

variable "backend_target_group_arn_suffix" {
  description = "Backend target group ARN suffix for UnHealthyHostCount dimensions"
  type        = string
}

variable "ecs_cluster_name" {
  description = "ECS Cluster name for CPU/Memory dashboard widgets"
  type        = string
}

variable "ecs_backend_service_name" {
  description = "ECS Backend Service name for CPU/Memory dashboard widgets"
  type        = string
}
