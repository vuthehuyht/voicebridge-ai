variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "ws-translation"
}

variable "mail_domain" {
  description = "Domain verified in SES and used for the sender address (dev: dev.<root>, prod: <root>)"
  type        = string
}

variable "route53_zone_id" {
  description = "Route 53 hosted zone that owns mail_domain (DKIM, MAIL FROM, DMARC records are created here)"
  type        = string
}

variable "sender_local_part" {
  description = "Local part of the transactional sender address (<local>@mail_domain)"
  type        = string
  default     = "no-reply"
}

variable "dmarc_policy" {
  description = "DMARC policy published for mail_domain (none | quarantine | reject)"
  type        = string
  default     = "none"

  validation {
    condition     = contains(["none", "quarantine", "reject"], var.dmarc_policy)
    error_message = "dmarc_policy must be one of: none, quarantine, reject."
  }
}

variable "sandbox_recipient_emails" {
  description = "While the SES account is in sandbox, only verified recipients receive mail. Each address gets a verification email from AWS."
  type        = list(string)
  default     = []
}
