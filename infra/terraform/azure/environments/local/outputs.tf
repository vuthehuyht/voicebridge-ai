output "resource_group_name" {
  value = module.speech.resource_group_name
}

output "speech_account_name" {
  value = module.speech.speech_account_name
}

output "speech_endpoint" {
  value = module.speech.speech_endpoint
}

output "speech_region" {
  value = module.speech.speech_region
}

output "speech_tts_rest_url" {
  value = module.speech.speech_tts_rest_url
}

output "speech_primary_key" {
  value     = module.speech.speech_primary_key
  sensitive = true
}

output "speech_secondary_key" {
  value     = module.speech.speech_secondary_key
  sensitive = true
}

output "budget_name" {
  description = "Monthly subscription cost budget name (null if budget_alert_emails is empty)"
  value       = length(azurerm_consumption_budget_subscription.monthly_cap) > 0 ? azurerm_consumption_budget_subscription.monthly_cap[0].name : null
}
