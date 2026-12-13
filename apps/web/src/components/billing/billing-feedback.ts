import { apiErrorMessage } from "@/lib/api-base";
import { type BillingMessageKey, billingMessages } from "@/lib/i18n/messages/billing";
import { translateFromDictionary } from "@/lib/i18n/translate";
import type { Locale, TranslationParams } from "@/lib/i18n/types";

/**
 * A banner message rendered for the locale active when it is displayed, not when the action
 * finished, so an open banner follows a later VI/EN switch.
 */
export type LocalizedText = (locale: Locale) => string;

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
