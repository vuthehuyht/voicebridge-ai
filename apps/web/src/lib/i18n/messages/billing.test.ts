import { describe, expect, it } from "vitest";
import { billingMessages } from "./billing";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("billingMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(billingMessages.vi).sort();
    const enKeys = Object.keys(billingMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof billingMessages.vi;
      expect(billingMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(billingMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(billingMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(billingMessages.vi[k])
      );
    }
  });

  it("localizes the plan credit reset date in vi", () => {
    expect(billingMessages.vi["bucketsSummary.planReset"]).toBe("Làm mới vào: {date}");
    expect(billingMessages.vi["bucketsSummary.planReset"]).not.toMatch(/reset/i);
  });
});
