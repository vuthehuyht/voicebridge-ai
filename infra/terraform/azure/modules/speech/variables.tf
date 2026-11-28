variable "project_name" {
  description = "Project prefix for Azure resource naming"
  type        = string
  default     = "ws-translation"
}

variable "environment" {
  description = "Deployment environment (local, dev, prod)"
  type        = string
}

variable "location" {
  description = "Azure region for SpeechServices (southeastasia matches AWS ap-southeast-1)"
  type        = string
  default     = "southeastasia"
}

variable "sku_name" {
  description = "Azure AI Speech SKU: F0 (Free 500k chars/mo) or S0 (Standard pay-as-you-go)"
  type        = string
  default     = "F0"

  validation {
    condition     = contains(["F0", "S0"], var.sku_name)
    error_message = "sku_name must be either 'F0' or 'S0'."
  }
}

variable "custom_subdomain_suffix" {
  description = "Optional custom suffix for globally unique Speech subdomain (defaults to random 8-hex)"
  type        = string
  default     = ""
}

variable "tags" {
  description = "Additional Azure tags applied to the Resource Group and Speech account"
  type        = map(string)
  default     = {}
}
