output "resource_group_name" {
  description = "Azure Resource Group containing the Speech Services account"
  value       = azurerm_resource_group.speech.name
}

output "speech_account_id" {
  description = "ARM resource ID of the Azure AI Speech account"
  value       = azurerm_cognitive_account.speech.id
}

output "speech_account_name" {
  description = "Name of the Azure AI Speech account"
  value       = azurerm_cognitive_account.speech.name
}

output "speech_endpoint" {
  description = "Cognitive Services endpoint URL"
  value       = azurerm_cognitive_account.speech.endpoint
}

output "speech_region" {
  description = "Azure region code to set as AZURE_SPEECH_REGION"
  value       = azurerm_cognitive_account.speech.location
}

output "speech_tts_rest_url" {
  description = "Azure Neural TTS REST endpoint used by backend httpx.AsyncClient"
  value       = "https://${azurerm_cognitive_account.speech.location}.tts.speech.microsoft.com/cognitiveservices/v1"
}

output "speech_primary_key" {
  description = "Primary subscription key to set as AZURE_SPEECH_KEY"
  value       = azurerm_cognitive_account.speech.primary_access_key
  sensitive   = true
}

output "speech_secondary_key" {
  description = "Secondary subscription key for key rotation"
  value       = azurerm_cognitive_account.speech.secondary_access_key
  sensitive   = true
}
