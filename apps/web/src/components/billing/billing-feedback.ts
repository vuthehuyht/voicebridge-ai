import { apiErrorMessage } from "@/lib/api-base";
import { type BillingMessageKey, billingMessages } from "@/lib/i18n/messages/billing";
import { translateFromDictionary } from "@/lib/i18n/translate";
import type { TranslationParams } from "@/lib/i18n/types";
import type { LocalizedText } from "@/lib/i18n/use-localized-message";

// Re-exported so billing callers keep importing it from here; the type lives in lib/i18n.
export type { LocalizedText };

/**
 * Page-level error/status banners on /dashboard/billing, shared by every billing tab so an
 * action in one section can report its outcome in the single banner area above the tabs.
 */
export interface BillingFeedback {
  showError: (message: LocalizedText) => void;
  showStatus: (message: LocalizedText) => void;
  /** Clears both banners before a new user action starts. */
  clear: () => void;
  clearError: () => void;
}

/** A billing dictionary entry, translated at display time. */
export function billingText(key: BillingMessageKey, params?: TranslationParams): LocalizedText {
  return (locale) => translateFromDictionary(billingMessages, locale, key, params);
}

/**
 * An API failure message, resolved at display time: backend error codes are translated for the
 * active locale, anything else falls back to the given billing key.
 */
export function billingApiError(
  error: unknown,
  fallbackKey: BillingMessageKey,
  resolve: (error: unknown, fallback: string) => string = apiErrorMessage
): LocalizedText {
  return (locale) => resolve(error, translateFromDictionary(billingMessages, locale, fallbackKey));
}
