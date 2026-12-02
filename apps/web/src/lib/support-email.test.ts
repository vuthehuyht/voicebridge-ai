import { afterEach, describe, expect, it, vi } from "vitest";
import { getSupportEmail } from "./support-email";

describe("getSupportEmail", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("returns the configured NEXT_PUBLIC_SUPPORT_EMAIL when set", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    expect(getSupportEmail()).toBe("support@dev.voicesbridgeai.shop");
  });

  it("trims surrounding whitespace from the configured value", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "  support@example.com  ");
    expect(getSupportEmail()).toBe("support@example.com");
  });

  it("falls back to support@voicebridgeai.com when unset or blank", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "");
    expect(getSupportEmail()).toBe("support@voicebridgeai.com");
  });
});
