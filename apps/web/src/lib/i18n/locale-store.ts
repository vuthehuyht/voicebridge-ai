import { DEFAULT_LOCALE, LOCALE_STORAGE_KEY, type Locale } from "./types";

type Listener = (locale: Locale) => void;

let currentLocale: Locale = DEFAULT_LOCALE;
const listeners = new Set<Listener>();

export function isSupportedLocale(value: unknown): value is Locale {
  return value === "vi" || value === "en";
}

export function getCurrentLocale(): Locale {
  return currentLocale;
}

export function readStoredLocale(): Locale {
  if (typeof window === "undefined") {
    return DEFAULT_LOCALE;
  }
  try {
    const raw = window.localStorage.getItem(LOCALE_STORAGE_KEY);
    return isSupportedLocale(raw) ? raw : DEFAULT_LOCALE;
  } catch {
    return DEFAULT_LOCALE;
  }
}

export function setCurrentLocale(next: Locale): void {
  const normalized: Locale = isSupportedLocale(next) ? next : DEFAULT_LOCALE;
  if (typeof window !== "undefined") {
    try {
      window.localStorage.setItem(LOCALE_STORAGE_KEY, normalized);
    } catch {
      // Ignore storage quota or private-mode restrictions.
    }
    if (typeof document !== "undefined") {
      document.documentElement.lang = normalized;
    }
  }
  if (currentLocale === normalized) {
    return;
  }
  currentLocale = normalized;
  for (const listener of listeners) {
    listener(currentLocale);
  }
}

export function hydrateLocaleFromStorage(): Locale {
  const stored = readStoredLocale();
  if (typeof document !== "undefined") {
    document.documentElement.lang = stored;
  }
  if (stored !== currentLocale) {
    currentLocale = stored;
    for (const listener of listeners) {
      listener(currentLocale);
    }
  }
  return currentLocale;
}

export function subscribeLocale(listener: Listener): () => void {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
}

export function resetLocaleStoreForTests(): void {
  currentLocale = DEFAULT_LOCALE;
  listeners.clear();
  if (typeof window !== "undefined") {
    try {
      window.localStorage.removeItem(LOCALE_STORAGE_KEY);
    } catch {
      // Ignore
    }
  }
  if (typeof document !== "undefined") {
    document.documentElement.lang = DEFAULT_LOCALE;
  }
}
