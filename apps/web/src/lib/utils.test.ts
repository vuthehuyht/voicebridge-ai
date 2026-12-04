import { describe, it, expect } from "vitest";
import {
  cn,
  formatCredits,
  formatCurrency,
  formatDate,
  formatDateTime,
  formatDateTimeVi,
  formatDateVi,
  formatDuration,
  parseDecimalNumber,
} from "./utils";

describe("utils module", () => {
  describe("cn", () => {
    it("merges class names correctly without conflicts", () => {
      expect(cn("px-2 py-1", "bg-white")).toBe("px-2 py-1 bg-white");
      expect(cn("p-2", "p-4")).toBe("p-4");
      expect(cn("text-red-500", undefined, null, false && "text-blue-500")).toBe("text-red-500");
    });
  });

  describe("formatCredits", () => {
    it("formats Credits with vi-VN thousand separators", () => {
      expect(formatCredits(200)).toBe("200 Cr");
      expect(formatCredits(1800)).toBe("1.800 Cr");
      expect(formatCredits(0)).toBe("0 Cr");
    });

    it("keeps at most 2 decimal places", () => {
      expect(formatCredits(5.5)).toBe("5,5 Cr");
      expect(formatCredits(0.126)).toBe("0,13 Cr");
    });
  });

  describe("formatCurrency", () => {
    it("formats USD currency correctly", () => {
      expect(formatCurrency(48.5, "USD")).toBe("$48.50");
      expect(formatCurrency(0, "USD")).toBe("$0.00");
    });

    it("formats VND currency correctly", () => {
      const v = formatCurrency(1235000, "VND");
      expect(v).toContain("1.235.000");
    });
  });

  describe("parseDecimalNumber", () => {
    it("parses valid decimal strings and finite numbers", () => {
      expect(parseDecimalNumber("1800.00")).toBe(1800);
      expect(parseDecimalNumber("50.25")).toBe(50.25);
      expect(parseDecimalNumber(42)).toBe(42);
      expect(parseDecimalNumber("0")).toBe(0);
    });

    it("returns fallback for nullish, blank, NaN, or non-finite inputs", () => {
      expect(parseDecimalNumber(null)).toBe(0);
      expect(parseDecimalNumber(undefined, 10)).toBe(10);
      expect(parseDecimalNumber("", 5)).toBe(5);
      expect(parseDecimalNumber("   ", 5)).toBe(5);
      expect(parseDecimalNumber("not-a-number", 7)).toBe(7);
      expect(parseDecimalNumber(Number.POSITIVE_INFINITY, 3)).toBe(3);
    });
  });

  describe("formatDuration", () => {
    it("formats seconds into mm:ss format", () => {
      expect(formatDuration(0)).toBe("00:00");
      expect(formatDuration(45)).toBe("00:45");
      expect(formatDuration(75)).toBe("01:15");
    });

    it("formats seconds into hh:mm:ss format when over 1 hour", () => {
      expect(formatDuration(3665)).toBe("01:01:05");
    });
  });
});

describe("formatDateVi / formatDateTimeVi", () => {
  it("formats ISO strings in vi-VN", () => {
    const iso = "2026-12-01T08:05:00Z";
    expect(formatDateVi(iso)).toBe(
      new Date(iso).toLocaleDateString("vi-VN", { day: "2-digit", month: "2-digit", year: "numeric" })
    );
    expect(formatDateTimeVi(iso)).toBe(
      new Date(iso).toLocaleString("vi-VN", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    );
  });

  it("returns null / em dash for missing or invalid dates", () => {
    expect(formatDateVi(null)).toBeNull();
    expect(formatDateVi("not-a-date")).toBeNull();
    expect(formatDateTimeVi(undefined)).toBe("—");
    expect(formatDateTimeVi("not-a-date")).toBe("—");
  });

  it("formats ISO strings in en-US when locale is 'en'", () => {
    const iso = "2026-12-01T08:05:00Z";
    expect(formatDate(iso, "en")).toBe(
      new Date(iso).toLocaleDateString("en-US", { day: "2-digit", month: "2-digit", year: "numeric" })
    );
    expect(formatDateTime(iso, "en")).toBe(
      new Date(iso).toLocaleString("en-US", {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    );
  });
});
