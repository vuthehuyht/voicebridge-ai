locals {
  alerts_topic_arn = var.create_sns_topic ? aws_sns_topic.alerts[0].arn : var.sns_topic_arn
}

resource "aws_sns_topic" "alerts" {
  count = var.create_sns_topic ? 1 : 0
  name  = "${var.project_name}-${var.environment}-alerts"

  tags = {
    Name        = "${var.project_name}-${var.environment}-alerts"
    Environment = var.environment
  }
}

resource "aws_sns_topic_subscription" "email" {
  count     = var.create_sns_topic && var.alert_email != "" ? 1 : 0
  topic_arn = aws_sns_topic.alerts[0].arn
  protocol  = "email"
  endpoint  = var.alert_email
}

resource "aws_sns_topic_subscription" "slack_webhook" {
  count     = nonsensitive(var.slack_webhook_url != "") ? 1 : 0
  topic_arn = local.alerts_topic_arn
  protocol  = "https"
  endpoint  = var.slack_webhook_url
}

# FR-603: Alert when End-to-End P95 translation latency exceeds 1,500ms for 3 consecutive minutes.
resource "aws_cloudwatch_metric_alarm" "e2e_latency_p95" {
  alarm_name          = "${var.project_name}-${var.environment}-e2e-latency-p95-high"
  comparison_operator = "GreaterThanThreshold"
  evaluation_periods  = 3
  metric_name         = "EndToEndLatencyMs"
  namespace           = var.metrics_namespace
  period              = 60
  extended_statistic  = "p95"
  threshold           = var.e2e_latency_p95_threshold_ms
  alarm_description   = "End-to-End P95 translation latency exceeded ${var.e2e_latency_p95_threshold_ms}ms for 3 consecutive minutes (FR-603)"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.alerts_topic_arn]
  ok_actions          = [local.alerts_topic_arn]

  dimensions = {
    Environment = var.app_env
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-e2e-latency-p95-high"
    Environment = var.environment
  }

  lifecycle {
    precondition {
      condition     = var.create_sns_topic || var.sns_topic_arn != ""
      error_message = "sns_topic_arn must be provided when create_sns_topic is false."
    }
  }
}

# Alert immediately on any per-second billing deduction or flush error.
resource "aws_cloudwatch_metric_alarm" "billing_deduction_errors" {
  alarm_name          = "${var.project_name}-${var.environment}-billing-deduction-errors"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 1
  metric_name         = "BillingDeductionErrorsCount"
  namespace           = var.metrics_namespace
  period              = 60
  statistic           = "Sum"
  threshold           = 1
  alarm_description   = "One or more credit billing deduction/flush errors occurred in ${var.environment}"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.alerts_topic_arn]
  ok_actions          = [local.alerts_topic_arn]

  dimensions = {
    Environment = var.app_env
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-billing-deduction-errors"
    Environment = var.environment
  }
}

# Alert when ALB detects unhealthy backend tasks for 2 consecutive minutes.
resource "aws_cloudwatch_metric_alarm" "alb_unhealthy_hosts" {
  alarm_name          = "${var.project_name}-${var.environment}-alb-unhealthy-hosts"
  comparison_operator = "GreaterThanOrEqualToThreshold"
  evaluation_periods  = 2
  metric_name         = "UnHealthyHostCount"
  namespace           = "AWS/ApplicationELB"
  period              = 60
  statistic           = "Maximum"
  threshold           = 1
  alarm_description   = "ALB target group has unhealthy backend task(s) for 2 consecutive minutes"
  treat_missing_data  = "notBreaching"
  alarm_actions       = [local.alerts_topic_arn]
  ok_actions          = [local.alerts_topic_arn]

  dimensions = {
    LoadBalancer = var.alb_arn_suffix
    TargetGroup  = var.backend_target_group_arn_suffix
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-alb-unhealthy-hosts"
    Environment = var.environment
  }
}

resource "aws_cloudwatch_dashboard" "main" {
  dashboard_name = "${var.project_name}-${var.environment}-observability"

  dashboard_body = jsonencode({
    widgets = [
      {
        type   = "metric"
        x      = 0
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "Realtime Pipeline Latency P95 (ms)"
          region  = var.aws_region
          stat    = "p95"
          period  = 60
          view    = "timeSeries"
          stacked = false
          metrics = [
            [var.metrics_namespace, "EndToEndLatencyMs", "Environment", var.app_env, { label = "EndToEnd P95" }],
            [var.metrics_namespace, "SttLatencyMs", "Environment", var.app_env, { label = "STT P95" }],
            [var.metrics_namespace, "MtLatencyMs", "Environment", var.app_env, { label = "MT P95" }],
            [var.metrics_namespace, "TtsLatencyMs", "Environment", var.app_env, { label = "TTS P95" }]
          ]
          annotations = {
            horizontal = [
              {
                label = "SLA Threshold (${var.e2e_latency_p95_threshold_ms}ms)"
                value = var.e2e_latency_p95_threshold_ms
              }
            ]
          }
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 0
        width  = 12
        height = 6
        properties = {
          title   = "End-to-End Latency Distribution (P50 / P95 / P99)"
          region  = var.aws_region
          period  = 60
          view    = "timeSeries"
          stacked = false
          metrics = [
            [var.metrics_namespace, "EndToEndLatencyMs", "Environment", var.app_env, { stat = "p50", label = "P50" }],
            ["...", { stat = "p95", label = "P95" }],
            ["...", { stat = "p99", label = "P99" }]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 6
        width  = 12
        height = 6
        properties = {
          title  = "Active Rooms & Online Listeners"
          region = var.aws_region
          stat   = "Maximum"
          period = 60
          view   = "timeSeries"
          metrics = [
            [var.metrics_namespace, "ActiveRoomsCount", "Environment", var.app_env, { label = "Active Rooms" }],
            [var.metrics_namespace, "TotalListenersCount", "Environment", var.app_env, { label = "Total Listeners" }]
          ]
        }
      },
      {
        type   = "metric"
        x      = 12
        y      = 6
        width  = 12
        height = 6
        properties = {
          title  = "Billing Deduction Errors & ALB 5xx"
          region = var.aws_region
          stat   = "Sum"
          period = 60
          view   = "timeSeries"
          metrics = [
            [var.metrics_namespace, "BillingDeductionErrorsCount", "Environment", var.app_env, { label = "Billing Errors" }],
            ["AWS/ApplicationELB", "HTTPCode_Target_5XX_Count", "LoadBalancer", var.alb_arn_suffix, { label = "ALB Target 5XX" }],
            ["AWS/ApplicationELB", "UnHealthyHostCount", "LoadBalancer", var.alb_arn_suffix, "TargetGroup", var.backend_target_group_arn_suffix, { stat = "Maximum", label = "Unhealthy Hosts" }]
          ]
        }
      },
      {
        type   = "metric"
        x      = 0
        y      = 12
        width  = 24
        height = 6
        properties = {
          title  = "ECS Backend CPU & Memory Utilization (%)"
          region = var.aws_region
          stat   = "Average"
          period = 60
          view   = "timeSeries"
          metrics = [
            ["AWS/ECS", "CPUUtilization", "ClusterName", var.ecs_cluster_name, "ServiceName", var.ecs_backend_service_name, { label = "CPU %" }],
            ["AWS/ECS", "MemoryUtilization", "ClusterName", var.ecs_cluster_name, "ServiceName", var.ecs_backend_service_name, { label = "Memory %" }]
          ]
        }
      }
    ]
  })
}
