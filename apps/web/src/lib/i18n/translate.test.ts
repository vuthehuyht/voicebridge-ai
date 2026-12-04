import { describe, expect, it } from "vitest";
import { interpolateTemplate, translateFromDictionary } from "./translate";
import type { LocaleMessages } from "./types";

describe("translate helpers", () => {
  const dict: LocaleMessages<"greeting" | "count"> = {
    vi: {
      greeting: "Xin chào, {name}",
      count: "Có {count} phòng",
    },
    en: {
      greeting: "Hello, {name}",
      count: "{count} rooms available",
    },
  };

  it("interpolates named parameters and keeps unmatched placeholders intact", () => {
    expect(interpolateTemplate("Hello {name}, {missing}", { name: "An" })).toBe(
      "Hello An, {missing}"
    );
    expect(interpolateTemplate("Plain text")).toBe("Plain text");
  });

  it("translates keys for vi and en", () => {
    expect(translateFromDictionary(dict, "vi", "greeting", { name: "Minh" })).toBe(
      "Xin chào, Minh"
    );
    expect(translateFromDictionary(dict, "en", "count", { count: 5 })).toBe(
      "5 rooms available"
    );
  });

  it("falls back to default locale ('vi') when target locale is missing a key", () => {
    const partial = {
      vi: { onlyVi: "Chỉ có tiếng Việt" },
      en: {} as Record<"onlyVi", string>,
    };
    expect(translateFromDictionary(partial, "en", "onlyVi")).toBe("Chỉ có tiếng Việt");
  });
});
