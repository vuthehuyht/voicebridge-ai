import { describe, expect, it } from "vitest";
import { adminMessages } from "./admin";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("adminMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(adminMessages.vi).sort();
    const enKeys = Object.keys(adminMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof adminMessages.vi;
      expect(adminMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(adminMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(adminMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(adminMessages.vi[k])
      );
    }
  });
});
