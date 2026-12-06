import { describe, expect, it } from "vitest";

import { formatSessionElapsed, parseOptionalMs, parseSessionClock } from "./transcript-time";

describe("formatSessionElapsed", () => {
  it("formats sub-hour times as zero-padded mm:ss", () => {
    expect(formatSessionElapsed(0)).toBe("00:00");
    expect(formatSessionElapsed(9_999)).toBe("00:09");
    expect(formatSessionElapsed(140_000)).toBe("02:20");
    expect(formatSessionElapsed(3_599_999)).toBe("59:59");
  });

  it("switches to h:mm:ss from one hour on", () => {
    expect(formatSessionElapsed(3_600_000)).toBe("1:00:00");
    expect(formatSessionElapsed(3_909_000)).toBe("1:05:09");
    expect(formatSessionElapsed(36_000_000)).toBe("10:00:00");
  });

  it("returns undefined when the server sent no time", () => {
    expect(formatSessionElapsed(null)).toBeUndefined();
    expect(formatSessionElapsed(undefined)).toBeUndefined();
    expect(formatSessionElapsed(-1)).toBeUndefined();
    expect(formatSessionElapsed(Number.NaN)).toBeUndefined();
  });
});

describe("parseOptionalMs", () => {
  it("accepts non-negative numbers and numeric strings", () => {
    expect(parseOptionalMs(140_000)).toBe(140_000);
    expect(parseOptionalMs("2500")).toBe(2_500);
    expect(parseOptionalMs(12.9)).toBe(12);
  });

  it("rejects missing, negative, boolean and non-numeric values", () => {
    expect(parseOptionalMs(null)).toBeNull();
    expect(parseOptionalMs(undefined)).toBeNull();
    expect(parseOptionalMs(-5)).toBeNull();
    expect(parseOptionalMs(true)).toBeNull();
    expect(parseOptionalMs("abc")).toBeNull();
  });
});

describe("parseSessionClock", () => {
  it("parses mm:ss and h:mm:ss labels and rejects invalid strings", () => {
    expect(parseSessionClock("02:15")).toBe(135_000);
    expect(parseSessionClock("1:05:09")).toBe(3_909_000);
    expect(parseSessionClock("x")).toBeNull();
    expect(parseSessionClock("00:99")).toBeNull();
  });

  it("inverts formatSessionElapsed across sub-hour and multi-hour values", () => {
    for (const ms of [0, 65_000, 3_909_000]) {
      const label = formatSessionElapsed(ms);
      expect(label).toBeDefined();
      expect(parseSessionClock(label!)).toBe(ms);
    }
  });
});
