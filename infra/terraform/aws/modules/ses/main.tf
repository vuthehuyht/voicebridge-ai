# Amazon SES transactional email (OTP, password reset, receipts) for one environment.
# Each env verifies its own domain identity so dev and prod can share one AWS account.
data "aws_region" "current" {}

locals {
  mail_from_domain = "mail.${var.mail_domain}"
  sender_email     = "${var.sender_local_part}@${var.mail_domain}"
}

resource "aws_sesv2_email_identity" "domain" {
  email_identity = var.mail_domain

  dkim_signing_attributes {
    next_signing_key_length = "RSA_2048_BIT"
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-ses-domain"
    Environment = var.environment
  }
}

# Easy DKIM: SES publishes 3 tokens that must resolve as CNAMEs for the identity to verify.
resource "aws_route53_record" "dkim" {
  count   = 3
  zone_id = var.route53_zone_id
  name    = "${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}._domainkey.${var.mail_domain}"
  type    = "CNAME"
  ttl     = 1800
  records = ["${aws_sesv2_email_identity.domain.dkim_signing_attributes[0].tokens[count.index]}.dkim.amazonses.com"]
}

# Custom MAIL FROM aligns the envelope sender with the domain so SPF passes DMARC alignment.
resource "aws_sesv2_email_identity_mail_from_attributes" "domain" {
  email_identity         = aws_sesv2_email_identity.domain.email_identity
  mail_from_domain       = local.mail_from_domain
  behavior_on_mx_failure = "USE_DEFAULT_VALUE"
}

resource "aws_route53_record" "mail_from_mx" {
  zone_id = var.route53_zone_id
  name    = local.mail_from_domain
  type    = "MX"
  ttl     = 1800
  records = ["10 feedback-smtp.${data.aws_region.current.name}.amazonses.com"]
}

resource "aws_route53_record" "mail_from_spf" {
  zone_id = var.route53_zone_id
  name    = local.mail_from_domain
  type    = "TXT"
  ttl     = 1800
  records = ["v=spf1 include:amazonses.com ~all"]
}

resource "aws_route53_record" "dmarc" {
  zone_id = var.route53_zone_id
  name    = "_dmarc.${var.mail_domain}"
  type    = "TXT"
  ttl     = 1800
  records = ["v=DMARC1; p=${var.dmarc_policy}; adkim=s; aspf=s"]
}

# Sandbox only: recipients must be verified identities (AWS emails each one a confirmation link).
resource "aws_sesv2_email_identity" "sandbox_recipient" {
  for_each       = toset(var.sandbox_recipient_emails)
  email_identity = each.value

  tags = {
    Environment = var.environment
    Purpose     = "ses-sandbox-recipient"
  }
}
