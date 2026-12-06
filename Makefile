# =============================================================================
# VoiceBridge AI - Realtime Speech-to-Speech & Speech-to-Text Translation
# Makefile for Development, Testing, Linting, and Infrastructure Management
# =============================================================================

.DEFAULT_GOAL := help
SHELL         := /bin/bash
AWS_PROFILE   ?= admin

# Color helpers for terminal output
ESC    := $(shell printf '\033')
BLUE   := $(ESC)[36m
GREEN  := $(ESC)[32m
YELLOW := $(ESC)[33m
RED    := $(ESC)[31m
RESET  := $(ESC)[0m

.PHONY: help
help: ## Display available commands with descriptions
	@echo ""
	@echo "VoiceBridge AI - Available Make Targets:"
	@echo "=========================================="
	@awk 'BEGIN {FS = ":.*?## "} /^[a-zA-Z_-]+:.*?## / {printf "  $(BLUE)%-18s$(RESET) %s\n", $$1, $$2}' $(MAKEFILE_LIST)
	@echo ""

# =============================================================================
# Dependencies Installation
# =============================================================================

.PHONY: install install-fe install-be
install: install-fe install-be ## Install all dependencies for Frontend and Backend

install-fe: ## Install Frontend dependencies (Next.js 15 via pnpm)
	@echo "$(GREEN)==> Installing Frontend dependencies (apps/web)...$(RESET)"
	cd apps/web && pnpm install

install-be: ## Install Backend dependencies (FastAPI via uv)
	@echo "$(GREEN)==> Installing Backend dependencies (apps/backend)...$(RESET)"
	cd apps/backend && uv sync

# =============================================================================
# Code Quality, Formatting & Linting
# =============================================================================

.PHONY: lint lint-fe lint-be lint-tf format format-fe format-be format-tf
lint: lint-fe lint-be lint-tf ## Run all linters (Frontend, Backend, Terraform)

lint-fe: ## Run ESLint and TypeScript typecheck on Frontend
	@echo "$(GREEN)==> Linting Frontend (apps/web)...$(RESET)"
	cd apps/web && pnpm lint && pnpm typecheck

lint-be: ## Run Ruff linter and mypy typecheck on Backend
	@echo "$(GREEN)==> Linting Backend (apps/backend)...$(RESET)"
	cd apps/backend && uv run ruff check . && uv run mypy app

lint-tf: ## Verify formatting and validity of all Terraform configurations
	@echo "$(GREEN)==> Checking Terraform formatting...$(RESET)"
	terraform fmt -check -recursive infra/terraform

format: format-fe format-be format-tf ## Format all Frontend, Backend, and Terraform code

format-fe: ## Format Frontend code
	@echo "$(GREEN)==> Formatting Frontend...$(RESET)"
	cd apps/web && pnpm lint --fix || true

format-be: ## Format Backend code using Ruff
	@echo "$(GREEN)==> Formatting Backend...$(RESET)"
	cd apps/backend && uv run ruff format . && uv run ruff check --fix .

format-tf: ## Format all Terraform files recursively
	@echo "$(GREEN)==> Formatting Terraform...$(RESET)"
	terraform fmt -recursive infra/terraform

# =============================================================================
# Automated Testing
# =============================================================================

.PHONY: test test-fe test-be
test: test-fe test-be ## Run all tests (Frontend Vitest + Backend Pytest)

test-fe: ## Run Frontend unit & component tests (Vitest)
	@echo "$(GREEN)==> Running Frontend tests (Vitest)...$(RESET)"
	cd apps/web && pnpm test:run

test-be: ## Run Backend async unit and integration tests (Pytest)
	@echo "$(GREEN)==> Running Backend tests (Pytest)...$(RESET)"
	cd apps/backend && uv run pytest -v

# =============================================================================
# Application Builds & Docker Packaging
# =============================================================================

.PHONY: build-fe build-docker-fe build-docker-be build-docker
build-fe: ## Build Next.js 15 Standalone application
	@echo "$(GREEN)==> Building Next.js Standalone Frontend...$(RESET)"
	cd apps/web && pnpm build

build-docker-fe: ## Build Frontend Docker container image
	@echo "$(GREEN)==> Building Frontend Docker image...$(RESET)"
	docker build -t voicebridgeai/web:test ./apps/web

build-docker-be: ## Build Backend Docker container image
	@echo "$(GREEN)==> Building Backend Docker image...$(RESET)"
	docker build -t voicebridgeai/backend:test ./apps/backend

build-docker: build-docker-fe build-docker-be ## Build both Frontend and Backend Docker images

# =============================================================================
# Local Development Servers
# =============================================================================

.PHONY: dev-fe dev-be db-migrate
dev-fe: ## Run Next.js frontend development server (Port 3000)
	cd apps/web && pnpm dev

dev-be: ## Run FastAPI backend development server (Port 8000)
	cd apps/backend && uv run uvicorn app.main:app --reload --port 8000 --ws websockets-sansio

db-migrate: ## Run Alembic database migrations up to head
	@echo "$(GREEN)==> Running Alembic database migrations (apps/backend)...$(RESET)"
	cd apps/backend && uv run alembic upgrade head

# =============================================================================
# Terraform Infrastructure Validation & Management
# =============================================================================

.PHONY: tf-init tf-validate
tf-init: ## Initialize Terraform for all AWS and Azure environments (local, dev, prod)
	@echo "$(GREEN)==> Initializing Terraform environments...$(RESET)"
	terraform -chdir=infra/terraform/aws/environments/local init
	terraform -chdir=infra/terraform/aws/environments/dev init
	terraform -chdir=infra/terraform/aws/environments/prod init
	terraform -chdir=infra/terraform/azure/environments/local init
	terraform -chdir=infra/terraform/azure/environments/dev init
	terraform -chdir=infra/terraform/azure/environments/prod init

tf-validate: ## Validate Terraform syntax for all AWS and Azure environments
	@echo "$(GREEN)==> Validating Terraform environments...$(RESET)"
	terraform -chdir=infra/terraform/aws/environments/local validate
	terraform -chdir=infra/terraform/aws/environments/dev validate
	terraform -chdir=infra/terraform/aws/environments/prod validate
	terraform -chdir=infra/terraform/azure/environments/local validate
	terraform -chdir=infra/terraform/azure/environments/dev validate
	terraform -chdir=infra/terraform/azure/environments/prod validate

# =============================================================================
# Deployment: Local Environment (DevBox EC2 + S3 + Cognito + AppSync)
# =============================================================================

.PHONY: plan-local deploy-local destroy-local
plan-local: ## Plan Local environment (Azure AI Speech first, then AWS + .env.dev)
	@echo "$(YELLOW)==> Planning Azure Local Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/local plan
	@echo "$(YELLOW)==> Planning AWS Local Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	@AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_primary_key 2>/dev/null || true); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_region 2>/dev/null || true); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_endpoint 2>/dev/null || true); \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_key="$$AZURE_KEY" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/local plan

deploy-local: ## Deploy Azure AI Speech first, then deploy AWS Local & write Azure outputs to .env.dev
	@echo "$(GREEN)==> Deploying Azure Local Environment (Speech + Budget)...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/local apply -auto-approve
	@echo "$(GREEN)==> Deploying AWS Local Environment & writing Azure outputs to .env.dev (Profile: $(AWS_PROFILE))...$(RESET)"
	@set -e; AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_primary_key); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_region); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/local output -raw speech_endpoint); \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_key="$$AZURE_KEY" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/local apply -auto-approve
	@echo "$(YELLOW)==> Once DevBox PostgreSQL finishes booting (~30s), run: make db-migrate$(RESET)"

destroy-local: ## Destroy AWS Local first, then Azure Local environment resources
	@echo "$(RED)==> Destroying AWS Local Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	AWS_PROFILE=$(AWS_PROFILE) terraform -chdir=infra/terraform/aws/environments/local destroy -auto-approve
	@echo "$(RED)==> Destroying Azure Local Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/local destroy -auto-approve

# Writes the Azure Speech key to Secrets Manager outside Terraform so it never lands in the AWS state.
# The key goes through a 0600 temp file in the working directory (deleted right after, also on
# failure) instead of argv or file:///dev/stdin: the Windows AWS CLI cannot open /dev/stdin, and a
# relative file:// path works for both the Windows and the Linux/macOS CLI.
define put_azure_secret
KMS_ARGS=""; if [ -n "$(2)" ] && AWS_PROFILE=$(AWS_PROFILE) aws kms describe-key --key-id $(2) >/dev/null 2>&1; then KMS_ARGS="--kms-key-id $(2)"; elif [ -n "$(2)" ]; then echo "WARNING: KMS alias $(2) not found yet; secret uses the default aws/secretsmanager key"; fi; \
SECRET_FILE=$$(umask 077; mktemp ./.azure-secret.XXXXXX); trap 'rm -f "$$SECRET_FILE"' EXIT; printf '%s' "$$AZURE_KEY" > "$$SECRET_FILE"; \
if AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager describe-secret --secret-id $(1) >/dev/null 2>&1; then AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager put-secret-value --secret-id $(1) --secret-string "file://$$SECRET_FILE" >/dev/null; else AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager create-secret --name $(1) $$KMS_ARGS --secret-string "file://$$SECRET_FILE" >/dev/null; fi; \
rm -f "$$SECRET_FILE"; trap - EXIT
endef

# =============================================================================
# Deployment: Dev Environment (Azure AI Speech F0 first, then AWS VPC, RDS, ECS, ALB)
# =============================================================================

.PHONY: plan-dev deploy-dev destroy-dev
plan-dev: ## Plan Dev environment (Azure AI Speech first, then AWS)
	@echo "$(YELLOW)==> Planning Azure Dev Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/dev plan
	@echo "$(YELLOW)==> Planning AWS Dev Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	@AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_primary_key 2>/dev/null || true); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_region 2>/dev/null || true); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_endpoint 2>/dev/null || true); \
	SECRET_NAME=$$(AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager describe-secret --secret-id voicebridgeai-dev-azure-speech-key --query Name --output text 2>/dev/null || true); \
	[ -n "$$SECRET_NAME" ] || echo "WARNING: secret voicebridgeai-dev-azure-speech-key not found; plan omits AZURE_SPEECH_KEY (run make deploy-dev to create it)"; \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_secret_name="$$SECRET_NAME" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/dev plan

deploy-dev: ## Deploy Azure AI Speech first, then deploy AWS Dev with Azure key in Secrets Manager
	@echo "$(GREEN)==> Deploying Azure Dev Environment (Speech F0 + Budget)...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/dev apply -auto-approve
	@echo "$(GREEN)==> Deploying AWS Dev Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	@set -e; AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_primary_key); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_region); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/dev output -raw speech_endpoint); \
	$(call put_azure_secret,voicebridgeai-dev-azure-speech-key); \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_secret_name="voicebridgeai-dev-azure-speech-key" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/dev apply -auto-approve

destroy-dev: ## Destroy AWS Dev first, then Azure Dev environment resources
	@echo "$(RED)==> Destroying AWS Dev Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	AWS_PROFILE=$(AWS_PROFILE) terraform -chdir=infra/terraform/aws/environments/dev destroy -auto-approve
	-AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager delete-secret --secret-id voicebridgeai-dev-azure-speech-key --force-delete-without-recovery >/dev/null
	@echo "$(RED)==> Destroying Azure Dev Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/dev destroy -auto-approve

# =============================================================================
# Deployment: Prod Environment (Azure AI Speech S0 first, then AWS Multi-AZ RDS, ECS, WAFv2)
# =============================================================================

.PHONY: plan-prod deploy-prod destroy-prod
plan-prod: ## Plan Production environment (Azure AI Speech first, then AWS)
	@echo "$(YELLOW)==> Planning Azure Production Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/prod plan
	@echo "$(YELLOW)==> Planning AWS Production Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	@AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_primary_key 2>/dev/null || true); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_region 2>/dev/null || true); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_endpoint 2>/dev/null || true); \
	SECRET_NAME=$$(AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager describe-secret --secret-id voicebridgeai-prod-azure-speech-key --query Name --output text 2>/dev/null || true); \
	[ -n "$$SECRET_NAME" ] || echo "WARNING: secret voicebridgeai-prod-azure-speech-key not found; plan omits AZURE_SPEECH_KEY (run make deploy-prod to create it)"; \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_secret_name="$$SECRET_NAME" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/prod plan

deploy-prod: ## Deploy Azure AI Speech first, then AWS Production (interactive confirmation required)
	@echo "$(GREEN)==> Deploying Azure Production Environment (Speech S0)...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/prod apply
	@echo "$(GREEN)==> Deploying AWS Production Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	@set -e; AZURE_KEY=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_primary_key); \
	AZURE_REGION=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_region); \
	AZURE_ENDPOINT=$$(terraform -chdir=infra/terraform/azure/environments/prod output -raw speech_endpoint); \
	$(call put_azure_secret,voicebridgeai-prod-azure-speech-key,alias/voicebridgeai-prod); \
	AWS_PROFILE=$(AWS_PROFILE) TF_VAR_azure_speech_secret_name="voicebridgeai-prod-azure-speech-key" TF_VAR_azure_speech_region="$$AZURE_REGION" TF_VAR_azure_speech_endpoint="$$AZURE_ENDPOINT" terraform -chdir=infra/terraform/aws/environments/prod apply

destroy-prod: ## Destroy AWS Production first, then Azure Production (interactive confirmation required)
	@echo "$(RED)==> Destroying AWS Production Environment (Profile: $(AWS_PROFILE))...$(RESET)"
	AWS_PROFILE=$(AWS_PROFILE) terraform -chdir=infra/terraform/aws/environments/prod destroy
	-AWS_PROFILE=$(AWS_PROFILE) aws secretsmanager delete-secret --secret-id voicebridgeai-prod-azure-speech-key --recovery-window-in-days 7 >/dev/null
	@echo "$(RED)==> Destroying Azure Production Environment...$(RESET)"
	terraform -chdir=infra/terraform/azure/environments/prod destroy
# =============================================================================
# Deployment: Azure AI Speech (Neural TTS for vi-VN, th-TH, id-ID)
# =============================================================================

.PHONY: plan-azure-local deploy-azure-local destroy-azure-local plan-azure-dev deploy-azure-dev destroy-azure-dev plan-azure-prod deploy-azure-prod destroy-azure-prod
plan-azure-local: ## Plan Azure AI Speech deployment for Local environment
	terraform -chdir=infra/terraform/azure/environments/local plan

deploy-azure-local: ## Deploy Azure AI Speech (F0 Free) for Local environment
	terraform -chdir=infra/terraform/azure/environments/local apply -auto-approve

destroy-azure-local: ## Destroy Azure AI Speech for Local environment
	terraform -chdir=infra/terraform/azure/environments/local destroy -auto-approve

plan-azure-dev: ## Plan Azure AI Speech deployment for Dev environment
	terraform -chdir=infra/terraform/azure/environments/dev plan

deploy-azure-dev: ## Deploy Azure AI Speech (F0 Free) for Dev environment
	terraform -chdir=infra/terraform/azure/environments/dev apply -auto-approve

destroy-azure-dev: ## Destroy Azure AI Speech for Dev environment
	terraform -chdir=infra/terraform/azure/environments/dev destroy -auto-approve

plan-azure-prod: ## Plan Azure AI Speech deployment for Production environment
	terraform -chdir=infra/terraform/azure/environments/prod plan

deploy-azure-prod: ## Deploy Azure AI Speech (S0 Standard) for Production environment
	terraform -chdir=infra/terraform/azure/environments/prod apply

destroy-azure-prod: ## Destroy Azure AI Speech for Production environment
	terraform -chdir=infra/terraform/azure/environments/prod destroy
