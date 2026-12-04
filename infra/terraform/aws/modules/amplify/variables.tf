variable "environment" {
  description = "Deployment environment name"
  type        = string
}

variable "project_name" {
  description = "Project identifier"
  type        = string
  default     = "voicebridgeai"
}

variable "branch_name" {
  description = "Amplify branch that CI deploys the static export to"
  type        = string
  default     = "main"
}

variable "api_base_url" {
  description = "Backend origin baked into the build as NEXT_PUBLIC_API_URL (no /api/v1 suffix)"
  type        = string
}

variable "stripe_publishable_key" {
  description = "Stripe publishable key (pk_test_/pk_live_) baked into the build; empty disables card checkout UI"
  type        = string
  default     = ""
}

variable "custom_domain" {
  description = "Domain to attach to the branch (e.g. dev.example.com or example.com); empty skips the association"
  type        = string
  default     = ""
}

variable "sub_domain_prefixes" {
  description = "Sub-domain prefixes mapped to the branch under custom_domain ('' = apex, 'www')"
  type        = list(string)
  default     = [""]
}

variable "support_email" {
  description = "Support contact address baked into the build as NEXT_PUBLIC_SUPPORT_EMAIL; empty omits the variable"
  type        = string
  default     = ""
}
