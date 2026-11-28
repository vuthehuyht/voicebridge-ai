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

provider "azurerm" {
  features {}
  subscription_id = var.azure_subscription_id
}

module "speech" {
  source = "../../modules/speech"

  project_name            = var.project_name
  environment             = "prod"
  location                = var.location
  sku_name                = var.sku_name
  custom_subdomain_suffix = var.custom_subdomain_suffix
}
