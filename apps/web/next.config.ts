import type { NextConfig } from "next";

// CI builds the Amplify release as a static export (NEXT_OUTPUT_EXPORT=true): the Amplify app is not
// connected to Git, and a manually deployed (zip) Amplify app can only serve static files, not SSR.
const isStaticExport = process.env.NEXT_OUTPUT_EXPORT === "true";

const isStandalone =
  !isStaticExport &&
  (process.env.NEXT_OUTPUT_STANDALONE === "true" || process.platform !== "win32");

const nextConfig: NextConfig = {
  // Standalone output for Linux Docker containers; disabled locally on Windows to prevent symlink EPERM
  output: isStaticExport ? "export" : isStandalone ? "standalone" : undefined,
  // Emit `page/index.html` so Amplify's static hosting resolves `/page/` without a `.html` suffix
  trailingSlash: isStaticExport,
  reactStrictMode: true,
};

export default nextConfig;
