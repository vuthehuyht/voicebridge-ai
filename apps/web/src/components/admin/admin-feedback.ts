import { ApiError } from "@/lib/api-base";
import { translateErrorCode } from "@/lib/errors/error-messages";
import { type AdminMessageKey, adminMessages } from "@/lib/i18n/messages/admin";
import { translateFromDictionary } from "@/lib/i18n/translate";
import type { TranslationParams } from "@/lib/i18n/types";
import type { LocalizedText } from "@/lib/i18n/use-localized-message";

/** An admin dictionary entry, translated at display time. */
export function adminText(key: AdminMessageKey, params?: TranslationParams): LocalizedText {
  return (locale) => translateFromDictionary(adminMessages, locale, key, params);
}

/**
 * An API failure message resolved at display time: backend error codes are translated for the
 * displayed locale, anything else falls back to the given admin key.
 */
export function adminApiError(error: unknown, fallbackKey: AdminMessageKey): LocalizedText {
  return (locale) => {
    const fallback = translateFromDictionary(adminMessages, locale, fallbackKey);
    return error instanceof ApiError
      ? translateErrorCode(error.code, error.details, fallback, locale)
      : fallback;
  };
}
