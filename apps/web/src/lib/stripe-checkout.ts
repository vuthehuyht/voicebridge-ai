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

/**
 * Opens a Stripe Checkout session in a new tab (used from the live Host Studio so the room's
 * WebSocket and mic stay connected). Returns false, without opening, for an untrusted URL.
 */
export function openStripeCheckoutInNewTab(checkoutUrl: string): boolean {
  if (typeof window === "undefined" || !isSafeStripeCheckoutUrl(checkoutUrl)) {
    return false;
  }
  window.open(checkoutUrl, "_blank", "noopener,noreferrer");
  return true;
}
