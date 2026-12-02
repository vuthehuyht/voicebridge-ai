import { describe, expect, it } from "vitest";
import { isSafeStripeCheckoutUrl } from "./stripe-checkout";

describe("isSafeStripeCheckoutUrl", () => {
  it("allows Stripe-hosted HTTPS checkout and same-origin URLs", () => {
    expect(isSafeStripeCheckoutUrl("https://checkout.stripe.com/c/pay/cs_test_1")).toBe(true);
    expect(isSafeStripeCheckoutUrl(`${window.location.origin}/dashboard/billing`)).toBe(true);
  });

  it("rejects other hosts, plain HTTP Stripe URLs and malformed input", () => {
    expect(isSafeStripeCheckoutUrl("https://evil.example.com/checkout")).toBe(false);
    expect(isSafeStripeCheckoutUrl("http://checkout.stripe.com/c/pay")).toBe(false);
    expect(isSafeStripeCheckoutUrl("javascript:alert(1)")).toBe(false);
    expect(isSafeStripeCheckoutUrl("not a url")).toBe(false);
  });
});
