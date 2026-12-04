export type Locale = "vi" | "en";

export const SUPPORTED_LOCALES: readonly Locale[] = ["vi", "en"] as const;
export const DEFAULT_LOCALE: Locale = "vi";
export const LOCALE_STORAGE_KEY = "voicebridge.locale";

export type TranslationParams = Record<string, string | number>;
export type LocaleMessages<K extends string> = Record<Locale, Record<K, string>>;
