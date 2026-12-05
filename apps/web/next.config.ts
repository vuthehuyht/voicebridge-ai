import type { NextConfig } from "next";

// CI builds the Amplify release as a static export (NEXT_OUTPUT_EXPORT=true): the Amplify app is not
// connected to Git, and a manually deployed (zip) Amplify app can only serve static files, not SSR.
const isStaticExport = process.env.NEXT_OUTPUT_EXPORT === "true";

const isStandalone =
  !isStaticExport &&
  (process.env.NEXT_OUTPUT_STANDALONE === "true" || process.platform !== "win32");

const isProduction = process.env.NODE_ENV === "production";

function toWebSocketOrigin(httpOrigin: string): string {
  return httpOrigin.replace(/^https:/, "wss:").replace(/^http:/, "ws:");
}

// Mirrors the Amplify `custom_headers` policy (infra/terraform/aws/modules/amplify) for the
// Docker/standalone server. A static export ignores `headers()`, so Amplify applies it there.
function buildContentSecurityPolicy(): string {
  const apiOrigin = process.env.NEXT_PUBLIC_API_URL ?? "";
  const cdnOrigin = process.env.NEXT_PUBLIC_CDN_URL ?? "";
  const cdn = cdnOrigin ? [cdnOrigin] : [];
  // Avatars are uploaded straight to S3 with a presigned POST (fetch => connect-src).
  const uploadOrigin = process.env.NEXT_PUBLIC_MEDIA_UPLOAD_ORIGIN ?? "";
  const connect = ["'self'", "https://api.stripe.com", "https://r.stripe.com", ...cdn, ...(uploadOrigin ? [uploadOrigin] : [])];
  if (apiOrigin) {
    connect.push(apiOrigin, toWebSocketOrigin(apiOrigin));
  }
  return [
    "default-src 'self'",
    "script-src 'self' 'unsafe-inline' https://js.stripe.com",
    "style-src 'self' 'unsafe-inline'",
    `img-src ${["'self'", "data:", "blob:", ...cdn].join(" ")}`,
    `media-src ${["'self'", "blob:", "data:", ...cdn].join(" ")}`,
    "font-src 'self' data:",
    `connect-src ${connect.join(" ")}`,
    "frame-src https://js.stripe.com https://hooks.stripe.com https://m.stripe.network",
    "worker-src 'self' blob:",
    "object-src 'none'",
    "base-uri 'self'",
    "form-action 'self'",
    "frame-ancestors 'none'",
  ].join("; ");
}

const securityHeaders = [
  { key: "X-Frame-Options", value: "DENY" },
  { key: "X-Content-Type-Options", value: "nosniff" },
  { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
  {
    key: "Permissions-Policy",
    value: "camera=(), geolocation=(), microphone=(self), display-capture=(self)",
  },
  // The dev server needs eval/HMR websockets, so only enforce the CSP on production builds.
  ...(isProduction
    ? [{ key: "Content-Security-Policy", value: buildContentSecurityPolicy() }]
    : []),
];

const nextConfig: NextConfig = {
  // Standalone output for Linux Docker containers; disabled locally on Windows to prevent symlink EPERM
  output: isStaticExport ? "export" : isStandalone ? "standalone" : undefined,
  // Emit `page/index.html` so Amplify's static hosting resolves `/page/` without a `.html` suffix
  trailingSlash: isStaticExport,
  reactStrictMode: true,
  ...(isStaticExport
    ? {}
    : {
        async headers() {
          return [{ source: "/:path*", headers: securityHeaders }];
        },
      }),
};

export default nextConfig;
