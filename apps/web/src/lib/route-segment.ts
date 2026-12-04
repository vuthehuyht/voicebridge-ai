/**
 * Placeholder value pre-rendered for dynamic routes in the static export.
 *
 * The site is deployed as a static export, so each dynamic route ships a single HTML file built
 * for this placeholder, and Amplify rewrites every real id to it. `useParams` therefore reports
 * the placeholder; the real id must be read from the browser URL instead (see `pathSegmentAt`).
 */
export const STATIC_EXPORT_PARAM_PLACEHOLDER = "_";

/**
 * Returns the URL path segment at `index` (0-based, ignoring empty segments and trailing slashes),
 * or "" when the path is too short. Route groups such as `(dashboard)` never appear in the URL.
 */
export function pathSegmentAt(pathname: string | null | undefined, index: number): string {
  const segments = (pathname ?? "").split("/").filter(Boolean);
  return segments[index] ?? "";
}
