import { afterEach, describe, expect, it, vi } from "vitest";
import { resolveSiteUrl } from "./site-url";

describe("resolveSiteUrl", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("returns undefined when NEXT_PUBLIC_SITE_URL is unset, blank or invalid", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "");
    expect(resolveSiteUrl()).toBeUndefined();
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "   ");
    expect(resolveSiteUrl()).toBeUndefined();
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "not a url");
    expect(resolveSiteUrl()).toBeUndefined();
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", "ftp://example.com");
    expect(resolveSiteUrl()).toBeUndefined();
  });

  it("returns the configured origin as a URL", () => {
    vi.stubEnv("NEXT_PUBLIC_SITE_URL", " https://dev.example.com ");
    expect(resolveSiteUrl()?.origin).toBe("https://dev.example.com");
  });
});
