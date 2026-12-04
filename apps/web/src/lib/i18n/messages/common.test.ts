import { describe, expect, it } from "vitest";
import { commonMessages } from "./common";

describe("commonMessages", () => {
  it("has matching non-empty keys in both vi and en", () => {
    const viKeys = Object.keys(commonMessages.vi).sort();
    const enKeys = Object.keys(commonMessages.en).sort();
    expect(enKeys).toEqual(viKeys);

    for (const key of viKeys) {
      const k = key as keyof typeof commonMessages.vi;
      expect(commonMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(commonMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
    }
  });
});
