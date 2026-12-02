/**
 * Only follow checkout URLs on Stripe's hosted domain (or our own origin for mock/offline
 * mode) so a tampered API response can never redirect the Host to a phishing page.
 */
export function isSafeStripeCheckoutUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === "https:" && parsed.hostname === "checkout.stripe.com") {
      return true;
    }
    return typeof window !== "undefined" && parsed.origin === window.location.origin;
  } catch {
    return false;
  }
}

/** Navigates to a Stripe Checkout session when its URL passes isSafeStripeCheckoutUrl. */
export function redirectToStripeCheckout(checkoutUrl: string): void {
  if (typeof window !== "undefined" && isSafeStripeCheckoutUrl(checkoutUrl)) {
    window.location.assign(checkoutUrl);
  }
}
