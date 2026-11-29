import { describe, expect, it } from "vitest";
import PricingPage from "./page";
import PricingCreditsProductPage from "@/app/products/pricing-credits/page";

describe("PricingPage (/pricing)", () => {
  it("re-exports the pricing-credits product page as-is", () => {
    expect(PricingPage).toBe(PricingCreditsProductPage);
  });
});
