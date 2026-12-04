import { DEFAULT_LOCALE, type Locale, type LocaleMessages, type TranslationParams } from "./types";

export function interpolateTemplate(template: string, params?: TranslationParams): string {
  if (!params) {
    return template;
  }
  return template.replace(/\{([a-zA-Z0-9_]+)\}/g, (match, key: string) => {
    if (Object.hasOwn(params, key)) {
      return String(params[key]);
    }
    return match;
  });
}

export function translateFromDictionary<K extends string>(
  dictionary: LocaleMessages<K>,
  locale: Locale,
  key: K,
  params?: TranslationParams
): string {
  const localeMap = dictionary[locale];
  const template =
    (localeMap && Object.hasOwn(localeMap, key) ? localeMap[key] : undefined) ??
    dictionary[DEFAULT_LOCALE][key] ??
    key;
  return interpolateTemplate(template, params);
}
