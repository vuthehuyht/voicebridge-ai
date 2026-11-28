terraform {
  required_version = ">= 1.5.0"

  required_providers {
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "~> 4.0"
    }
    random = {
      source  = "hashicorp/random"
      version = "~> 3.6"
    }
  }
}

resource "random_id" "suffix" {
  byte_length = 4
}

locals {
  suffix    = var.custom_subdomain_suffix != "" ? var.custom_subdomain_suffix : random_id.suffix.hex
  subdomain = "${var.project_name}-${var.environment}-speech-${local.suffix}"
  rg_name   = "rg-${var.project_name}-${var.environment}-speech"
  merged_tags = merge(
    {
      Project     = var.project_name
      Environment = var.environment
      ManagedBy   = "Terraform"
      Component   = "azure-ai-speech"
    },
    var.tags
  )
}

resource "azurerm_resource_group" "speech" {
  name     = local.rg_name
  location = var.location
  tags     = local.merged_tags
}

resource "azurerm_cognitive_account" "speech" {
  name                          = local.subdomain
  location                      = azurerm_resource_group.speech.location
  resource_group_name           = azurerm_resource_group.speech.name
  kind                          = "SpeechServices"
  sku_name                      = var.sku_name
  custom_subdomain_name         = local.subdomain
  public_network_access_enabled = true
  tags                          = local.merged_tags
}
