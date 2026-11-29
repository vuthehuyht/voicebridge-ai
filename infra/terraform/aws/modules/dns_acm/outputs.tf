output "zone_id" {
  description = "Route 53 Hosted Zone ID for the root domain"
  value       = data.aws_route53_zone.this.zone_id
}

output "alb_certificate_arn" {
  description = "Validated ACM certificate ARN for ALB (primary region)"
  value       = aws_acm_certificate_validation.alb.certificate_arn
}

output "cloudfront_certificate_arn" {
  description = "Validated ACM certificate ARN for CloudFront (us-east-1)"
  value       = aws_acm_certificate_validation.cloudfront.certificate_arn
}
