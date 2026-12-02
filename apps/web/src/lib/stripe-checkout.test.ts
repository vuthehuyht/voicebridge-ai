import { afterEach, describe, expect, it, vi } from "vitest";
import { isSafeStripeCheckoutUrl, openStripeCheckoutInNewTab } from "./stripe-checkout";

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

describe("openStripeCheckoutInNewTab", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("opens a Stripe checkout URL in a new tab without an opener reference", () => {
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    expect(openStripeCheckoutInNewTab("https://checkout.stripe.com/c/pay/cs_test_1")).toBe(true);
    expect(openSpy).toHaveBeenCalledWith(
      "https://checkout.stripe.com/c/pay/cs_test_1",
      "_blank",
      "noopener,noreferrer"
    );
  });

  it("refuses to open a URL outside Stripe or our own origin", () => {
    const openSpy = vi.spyOn(window, "open").mockImplementation(() => null);

    expect(openStripeCheckoutInNewTab("https://evil.example.com/checkout")).toBe(false);
    expect(openStripeCheckoutInNewTab("javascript:alert(1)")).toBe(false);
    expect(openSpy).not.toHaveBeenCalled();
  });
});
