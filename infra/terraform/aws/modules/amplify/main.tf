# AWS Amplify Hosting for the Next.js 15 frontend, served as a static export.
# The app is NOT connected to Git: Terraform can (re)create it without a GitHub token, Amplify never
# builds on its own, and .github/workflows/deploy.yml builds `out/` and uploads it as a zip
# (create-deployment -> upload -> start-deployment), finding the app by name.
# Manually deployed Amplify apps only serve static files, which is why the frontend uses `output: "export"`.

locals {
  # Static index routes whose prefix also hosts a dynamic `[id]` child route.
  # Must appear BEFORE `dynamic_route_rules` so Amplify does not match `index.html` or `index.txt`
  # against `<id>` and rewrite the list page to the `[id]` detail placeholder.
  static_index_routes = [
    "/admin/hosts",
  ]

  static_index_route_rules = flatten([
    for prefix in local.static_index_routes : [
      { source = "${prefix}/index.txt", target = "${prefix}/index.txt" },
      { source = "${prefix}/index.html", target = "${prefix}/index.html" },
      { source = "${prefix}/", target = "${prefix}/index.html" },
      { source = prefix, target = "${prefix}/index.html" },
    ]
  ])

  # Dynamic routes ship one placeholder page ("_", see apps/web/src/lib/route-segment.ts); every real
  # id is rewritten to it. `index.txt` is the RSC payload fetched on client-side navigation.
  # `<id>` matches a single path segment, so a nested page under a dynamic segment (the SCR-05
  # history screen) needs its own entry; nested entries come first to keep the list readable.
  dynamic_routes = [
    { prefix = "/admin/hosts", suffix = "" },
    { prefix = "/dashboard/rooms", suffix = "/history" },
    { prefix = "/dashboard/rooms", suffix = "" },
    { prefix = "/r", suffix = "" },
    { prefix = "/s", suffix = "" },
  ]

  dynamic_route_rules = flatten([
    for route in local.dynamic_routes : [
      { source = "${route.prefix}/<id>${route.suffix}/index.txt", target = "${route.prefix}/_${route.suffix}/index.txt" },
      { source = "${route.prefix}/<id>${route.suffix}/", target = "${route.prefix}/_${route.suffix}/index.html" },
      { source = "${route.prefix}/<id>${route.suffix}", target = "${route.prefix}/_${route.suffix}/index.html" },
    ]
  ])

  # The browser talks to the backend over HTTPS (REST) and WSS (/ws/v1/*), to Stripe for card
  # entry and to the CDN for TTS audio (prefetched via fetch) and avatars.
  api_ws_url     = replace(replace(var.api_base_url, "https://", "wss://"), "http://", "ws://")
  cdn_sources    = compact([var.cdn_base_url])
  upload_sources = compact([var.media_upload_origin])
  stripe_js      = "https://js.stripe.com"
  stripe_api     = "https://api.stripe.com"
  stripe_hooks   = "https://hooks.stripe.com"
  stripe_net     = "https://m.stripe.network"
  stripe_r       = "https://r.stripe.com"

  content_security_policy = join("; ", [
    "default-src 'self'",
    # Next.js static export inlines hydration/bootstrap scripts, so 'unsafe-inline' is required
    # until nonces/hashes are wired into the export.
    "script-src 'self' 'unsafe-inline' ${local.stripe_js}",
    "style-src 'self' 'unsafe-inline'",
    "img-src ${join(" ", concat(["'self'", "data:", "blob:"], local.cdn_sources))}",
    "media-src ${join(" ", concat(["'self'", "blob:", "data:"], local.cdn_sources))}",
    "font-src 'self' data:",
    "connect-src ${join(" ", concat(["'self'", var.api_base_url, local.api_ws_url, local.stripe_api, local.stripe_r], local.cdn_sources, local.upload_sources))}",
    "frame-src ${local.stripe_js} ${local.stripe_hooks} ${local.stripe_net}",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ])

  security_headers = [
    { key = "Content-Security-Policy", value = local.content_security_policy },
    { key = "X-Frame-Options", value = "DENY" },
    { key = "X-Content-Type-Options", value = "nosniff" },
    { key = "Referrer-Policy", value = "strict-origin-when-cross-origin" },
    { key = "Permissions-Policy", value = "camera=(), geolocation=(), microphone=(self), display-capture=(self)" },
    { key = "Strict-Transport-Security", value = "max-age=31536000; includeSubDomains" },
  ]

  custom_headers = yamlencode({
    customHeaders = [
      { pattern = "**", headers = local.security_headers },
      {
        pattern = "/s/**"
        headers = [
          { key = "Referrer-Policy", value = "no-referrer" },
          { key = "X-Robots-Tag", value = "noindex, nofollow" },
        ]
      },
      # Next.js exports the share image without a file extension, so Amplify cannot infer its type.
      {
        pattern = "/opengraph-image"
        headers = [{ key = "Content-Type", value = "image/png" }]
      },
    ]
  })
}

resource "aws_amplify_app" "web" {
  name     = "${var.project_name}-${var.environment}-web"
  platform = "WEB"

  enable_branch_auto_build    = false
  enable_branch_auto_deletion = false
  enable_auto_branch_creation = false

  # Applied by Amplify Hosting itself, so it also covers the Git-less static export.
  custom_headers = local.custom_headers

  # NEXT_PUBLIC_* values are baked in at build time; CI reads them from this app before `pnpm build`,
  # so Terraform stays the single source of truth. Empty values are omitted: Amplify rejects them.
  environment_variables = merge(
    { NEXT_PUBLIC_API_URL = var.api_base_url },
    var.stripe_publishable_key != "" ? { NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY = var.stripe_publishable_key } : {},
    var.support_email != "" ? { NEXT_PUBLIC_SUPPORT_EMAIL = var.support_email } : {},
    # Public origin for absolute share-preview (Open Graph) URLs; the app domain is the branch apex.
    var.custom_domain != "" ? { NEXT_PUBLIC_SITE_URL = "https://${var.custom_domain}" } : {}
  )

  # Order matters: Amplify applies the first matching rule.
  dynamic "custom_rule" {
    for_each = concat(local.static_index_route_rules, local.dynamic_route_rules)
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
