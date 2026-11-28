variable "azure_subscription_id" {
  description = "Optional Azure Subscription ID (leave null to use ARM_SUBSCRIPTION_ID env var or az login default)"
  type        = string
  default     = null
}

variable "project_name" {
  description = "Project prefix for Azure resource naming"
  type        = string
  default     = "ws-translation"
}

variable "location" {
  description = "Azure region for SpeechServices (southeastasia matches AWS ap-southeast-1)"
  type        = string
  default     = "southeastasia"
}

variable "sku_name" {
  description = "Azure AI Speech SKU (F0 Free for local/dev, S0 Standard for prod)"
  type        = string
  default     = "F0"
}

variable "custom_subdomain_suffix" {
  description = "Optional custom suffix for globally unique Speech subdomain"
  type        = string
  default     = ""
}
