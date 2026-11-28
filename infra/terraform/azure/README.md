# Azure AI Speech Terraform Infrastructure

Infrastructure as Code (IaC) for **Azure AI Speech Services (`SpeechServices`)** in **`southeastasia`** (Singapore), providing Neural TTS for `vi-VN` (`vi-VN-HoaiMyNeural` / `vi-VN-NamMinhNeural`), `th-TH`, and `id-ID` (`FR-305`).

---

## 1. Environments Overview

| Environment | Directory | SKU | Cost Profile |
| :--- | :--- | :---: | :--- |
| **`local`** | `environments/local/` | `F0` | Free tier (500k characters/month) |
| **`dev`** | `environments/dev/` | `F0` | Free tier (500k characters/month) |
| **`prod`** | `environments/prod/` | `S0` | Pay-as-you-go (`$16 / 1M` characters, commercial use) |

---

## 2. Quick Start (`local`)

```powershell
# 1. Authenticate Azure CLI (specify tenant if MFA is required)
az login --tenant <TENANT_ID>
az account show --query "{name:name, id:id}" -o table

# 2. Initialize & Apply
cd infra/terraform/azure/environments/local
terraform init
terraform plan
terraform apply

# 3. Export outputs for apps/backend/.env.dev
terraform output -raw speech_region
terraform output -raw speech_primary_key
```

Add the two values to `apps/backend/.env.dev` (or AWS Secrets Manager in `dev`/`prod`):

```env
AZURE_SPEECH_REGION=southeastasia
AZURE_SPEECH_KEY=<speech_primary_key>
```
