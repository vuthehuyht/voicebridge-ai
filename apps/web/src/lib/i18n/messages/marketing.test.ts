import { describe, expect, it } from "vitest";
import { marketingMessages } from "./marketing";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("marketingMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(marketingMessages.vi).sort();
    const enKeys = Object.keys(marketingMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof marketingMessages.vi;
      expect(marketingMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(marketingMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(marketingMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(marketingMessages.vi[k])
      );
    }
  });
});
