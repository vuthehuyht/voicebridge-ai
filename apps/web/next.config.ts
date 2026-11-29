import type { NextConfig } from "next";

// Amplify Hosting (SSR / WEB_COMPUTE) packages the default .next output itself, so standalone
// output is unnecessary there and only adds a non-default layout; AWS_APP_ID is set in every Amplify build.
const isAmplifyBuild = Boolean(process.env.AWS_APP_ID);

const isStandalone =
  !isAmplifyBuild && (process.env.NEXT_OUTPUT_STANDALONE === "true" || process.platform !== "win32");

const nextConfig: NextConfig = {
  // Use standalone output in Linux Docker containers / CI; disable locally on Windows to prevent symlink EPERM
  output: isStandalone ? "standalone" : undefined,
  reactStrictMode: true,
};

export default nextConfig;
