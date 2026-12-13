import { describe, expect, it } from "vitest";
import { getFaqCategories } from "./help-faq-data";

describe("help-faq-data", () => {
  it("returns localized FAQ categories for vi and en", () => {
    const viCategories = getFaqCategories("vi");
    const enCategories = getFaqCategories("en");

    expect(viCategories).toHaveLength(6);
    expect(enCategories).toHaveLength(6);
    expect(enCategories[0].title).toBe("Account & sign-in");
    for (const cat of viCategories) {
      expect(cat.items.length).toBeGreaterThan(0);
      for (const item of cat.items) {
        expect(item.question.trim().length).toBeGreaterThan(0);
        expect(item.answer.trim().length).toBeGreaterThan(0);
      }
    }
  });
});
