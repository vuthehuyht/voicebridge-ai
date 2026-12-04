import { describe, expect, it } from "vitest";
import { authMessages } from "./auth";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("authMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(authMessages.vi).sort();
    const enKeys = Object.keys(authMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof authMessages.vi;
      expect(authMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(authMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(authMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(authMessages.vi[k])
      );
    }
  });
});
