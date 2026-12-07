/**
 * Public origin of the web app, baked in at build time (Terraform sets NEXT_PUBLIC_SITE_URL
 * on the Amplify app when a custom domain exists). When it is undefined, Next.js falls back to
 * http://localhost:3000 for absolute metadata URLs (og:image, canonical), so every deployed
 * build must set it: the deploy workflow fails without it.
 */
export function resolveSiteUrl(): URL | undefined {
  const raw = process.env.NEXT_PUBLIC_SITE_URL?.trim();
  if (!raw) {
    return undefined;
  }
  try {
    const url = new URL(raw);
    return url.protocol === "https:" || url.protocol === "http:" ? url : undefined;
  } catch {
    return undefined;
  }
}
