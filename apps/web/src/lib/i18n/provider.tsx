"use client";

import React, { createContext, useCallback, useContext, useEffect, useMemo, useSyncExternalStore } from "react";
import {
  getCurrentLocale,
  hydrateLocaleFromStorage,
  setCurrentLocale,
  subscribeLocale,
} from "./locale-store";
import { translateFromDictionary } from "./translate";
import {
  DEFAULT_LOCALE,
  LOCALE_STORAGE_KEY,
  type Locale,
  type LocaleMessages,
  type TranslationParams,
} from "./types";

interface I18nContextValue {
  locale: Locale;
  setLocale: (locale: Locale) => void;
}

const I18nContext = createContext<I18nContextValue>({
  locale: DEFAULT_LOCALE,
  setLocale: setCurrentLocale,
});

function getServerSnapshot(): Locale {
  return DEFAULT_LOCALE;
}

export function I18nProvider({ children }: { children: React.ReactNode }) {
  const locale = useSyncExternalStore(subscribeLocale, getCurrentLocale, getServerSnapshot);

  useEffect(() => {
    hydrateLocaleFromStorage();
    const handleStorage = (event: StorageEvent) => {
      if (event.key === LOCALE_STORAGE_KEY || event.key === null) {
        hydrateLocaleFromStorage();
      }
    };
    window.addEventListener("storage", handleStorage);
    return () => {
      window.removeEventListener("storage", handleStorage);
    };
  }, []);

  const handleSetLocale = useCallback((next: Locale) => {
    setCurrentLocale(next);
  }, []);

  const value = useMemo(
    () => ({
      locale,
      setLocale: handleSetLocale,
    }),
    [locale, handleSetLocale]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}

export function useDomainTranslator<K extends string>(
  dictionary: LocaleMessages<K>
): (key: K, params?: TranslationParams) => string {
  const { locale } = useI18n();
  return useCallback(
    (key: K, params?: TranslationParams) =>
      translateFromDictionary(dictionary, locale, key, params),
    [dictionary, locale]
  );
}
