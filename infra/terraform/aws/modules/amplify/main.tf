# AWS Amplify Hosting for the Next.js 15 frontend (SSR via WEB_COMPUTE).
# Build spec lives in the repo (amplify.yml) so it is versioned with the app code.
resource "aws_amplify_app" "web" {
  name         = "${var.project_name}-${var.environment}-web"
  repository   = var.repository_url
  access_token = var.github_access_token != "" ? var.github_access_token : null
  platform     = "WEB_COMPUTE"

  # Releases are triggered explicitly by .github/workflows/deploy.yml (aws amplify start-job)
  enable_branch_auto_build    = false
  enable_branch_auto_deletion = false
  enable_auto_branch_creation = false

  # Empty values are omitted: Amplify rejects blank environment variable values.
  environment_variables = merge(
    {
      AMPLIFY_MONOREPO_APP_ROOT = var.app_root
      NEXT_PUBLIC_API_URL       = var.api_base_url
    },
    var.stripe_publishable_key != "" ? { NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY = var.stripe_publishable_key } : {},
    var.support_email != "" ? { NEXT_PUBLIC_SUPPORT_EMAIL = var.support_email } : {}
  )

  lifecycle {
    # The token is write-only and only needed on create; imported apps keep their existing connection.
    ignore_changes = [access_token, oauth_token]
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-web"
    Environment = var.environment
  }
}

resource "aws_amplify_branch" "main" {
  app_id      = aws_amplify_app.web.id
  branch_name = var.branch_name
  framework   = "Next.js - SSR"
  stage       = var.environment == "prod" ? "PRODUCTION" : "DEVELOPMENT"

  enable_auto_build = false

  tags = {
    Name        = "${var.project_name}-${var.environment}-web-${var.branch_name}"
    Environment = var.environment
  }
}

# Route 53 hosted zone is in the same account, so Amplify creates the DNS records itself.
resource "aws_amplify_domain_association" "web" {
  count = var.custom_domain != "" ? 1 : 0

  app_id                = aws_amplify_app.web.id
  domain_name           = var.custom_domain
  wait_for_verification = false

  certificate_settings {
    type = "AMPLIFY_MANAGED"
  }

  dynamic "sub_domain" {
    for_each = toset(var.sub_domain_prefixes)
    content {
      branch_name = aws_amplify_branch.main.branch_name
      prefix      = sub_domain.value
    }
  }
}
