import { describe, expect, it } from "vitest";
import { dashboardMessages } from "./dashboard";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("dashboardMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(dashboardMessages.vi).sort();
    const enKeys = Object.keys(dashboardMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as keyof typeof dashboardMessages.vi;
      expect(dashboardMessages.vi[k].trim().length).toBeGreaterThan(0);
      expect(dashboardMessages.en[k].trim().length).toBeGreaterThan(0);
      expect(extractPlaceholders(dashboardMessages.vi[k])).toEqual(
        extractPlaceholders(dashboardMessages.en[k])
      );
    }
  });

  it("localizes the plan credit reset date in vi", () => {
    expect(dashboardMessages.vi["wallet.planReset"]).toBe("Làm mới {date}");
    expect(dashboardMessages.vi["wallet.planReset"]).not.toMatch(/reset/i);
  });
});
