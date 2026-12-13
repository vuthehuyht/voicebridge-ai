output "api_id" {
  description = "The ID of the AppSync Events API"
  value       = aws_cloudformation_stack.events.outputs["AppSyncApiId"]
}

output "api_arn" {
  description = "The ARN of the AppSync Events API"
  value       = aws_cloudformation_stack.events.outputs["AppSyncApiArn"]
}

output "appsync_http_url" {
  description = "HTTP publish base URL of the AppSync Events API"
  value       = "https://${aws_cloudformation_stack.events.outputs["HttpEndpointDns"]}"
}

output "appsync_realtime_url" {
  description = "WebSocket Realtime URL of the AppSync Events API"
  value       = "wss://${aws_cloudformation_stack.events.outputs["RealtimeEndpointDns"]}/event/realtime"
}

output "api_key" {
  description = "Subscribe-only API key for AppSync Events listener connections"
  value       = aws_cloudformation_stack.events.outputs["ApiKey"]
  sensitive   = true
}
