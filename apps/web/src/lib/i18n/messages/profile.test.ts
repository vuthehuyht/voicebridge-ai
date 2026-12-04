import { describe, expect, it } from "vitest";
import { profileMessages } from "./profile";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("profileMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(profileMessages.vi).sort();
    const enKeys = Object.keys(profileMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof profileMessages.vi;
      expect(profileMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(profileMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(profileMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(profileMessages.vi[k])
      );
    }
  });
});
