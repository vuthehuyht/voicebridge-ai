# AWS Amplify Hosting for the Next.js 15 frontend, served as a static export.
# The app is NOT connected to Git: Terraform can (re)create it without a GitHub token, Amplify never
# builds on its own, and .github/workflows/deploy.yml builds `out/` and uploads it as a zip
# (create-deployment -> upload -> start-deployment), finding the app by name.
# Manually deployed Amplify apps only serve static files, which is why the frontend uses `output: "export"`.

locals {
  # Dynamic routes ship one placeholder page ("_", see apps/web/src/lib/route-segment.ts); every real
  # id is rewritten to it. `index.txt` is the RSC payload fetched on client-side navigation.
  dynamic_route_prefixes = ["/dashboard/rooms", "/r"]

  dynamic_route_rules = flatten([
    for prefix in local.dynamic_route_prefixes : [
      { source = "${prefix}/<id>/index.txt", target = "${prefix}/_/index.txt" },
      { source = "${prefix}/<id>/", target = "${prefix}/_/index.html" },
      { source = "${prefix}/<id>", target = "${prefix}/_/index.html" },
    ]
  ])
}

resource "aws_amplify_app" "web" {
  name     = "${var.project_name}-${var.environment}-web"
  platform = "WEB"

  enable_branch_auto_build    = false
  enable_branch_auto_deletion = false
  enable_auto_branch_creation = false

  # NEXT_PUBLIC_* values are baked in at build time; CI reads them from this app before `pnpm build`,
  # so Terraform stays the single source of truth. Empty values are omitted: Amplify rejects them.
  environment_variables = merge(
    { NEXT_PUBLIC_API_URL = var.api_base_url },
    var.stripe_publishable_key != "" ? { NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY = var.stripe_publishable_key } : {},
    var.support_email != "" ? { NEXT_PUBLIC_SUPPORT_EMAIL = var.support_email } : {}
  )

  # Order matters: Amplify applies the first matching rule.
  dynamic "custom_rule" {
    for_each = local.dynamic_route_rules
    content {
      source = custom_rule.value.source
      target = custom_rule.value.target
      status = "200"
    }
  }

  # Any other missing path returns the exported 404 page with HTTP 404.
  custom_rule {
    source = "/<*>"
    target = "/404.html"
    status = "404-200"
  }

  tags = {
    Name        = "${var.project_name}-${var.environment}-web"
    Environment = var.environment
  }
}

resource "aws_amplify_branch" "main" {
  app_id      = aws_amplify_app.web.id
  branch_name = var.branch_name
  framework   = "Next.js - SSG"
  stage       = var.environment == "prod" ? "PRODUCTION" : "DEVELOPMENT"

  # No Git source: releases happen only when CI uploads a build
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
