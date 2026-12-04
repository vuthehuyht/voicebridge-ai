import { describe, expect, it } from "vitest";
import { roomsMessages } from "./rooms";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("roomsMessages", () => {
  it("has matching non-empty keys and placeholders in both vi and en", () => {
    const viKeys = Object.keys(roomsMessages.vi).sort();
    const enKeys = Object.keys(roomsMessages.en).sort();
    expect(enKeys).toEqual(viKeys);

    for (const key of viKeys) {
      const k = key as keyof typeof roomsMessages.vi;
      expect(roomsMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(roomsMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(roomsMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(roomsMessages.vi[k])
      );
    }
  });
});
