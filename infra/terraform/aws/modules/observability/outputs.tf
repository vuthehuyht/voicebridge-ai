output "alerts_sns_topic_arn" {
  description = "SNS topic ARN receiving CloudWatch alarm notifications"
  value       = local.alerts_topic_arn
}

output "cloudwatch_dashboard_name" {
  description = "Name of the CloudWatch observability dashboard"
  value       = aws_cloudwatch_dashboard.main.dashboard_name
}

output "e2e_latency_alarm_arn" {
  description = "ARN of the End-to-End P95 latency CloudWatch alarm"
  value       = aws_cloudwatch_metric_alarm.e2e_latency_p95.arn
}
