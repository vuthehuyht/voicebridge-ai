output "sender_email" {
  description = "Verified transactional sender address (SES_SENDER_EMAIL)"
  value       = local.sender_email
}

output "domain_identity_arn" {
  description = "ARN of the SES domain identity"
  value       = aws_sesv2_email_identity.domain.arn
}

output "mail_domain" {
  description = "Domain verified in SES"
  value       = var.mail_domain
}
