import { afterEach, describe, expect, it, vi } from "vitest";
import {
  getCurrentLocale,
  hydrateLocaleFromStorage,
  isSupportedLocale,
  readStoredLocale,
  resetLocaleStoreForTests,
  setCurrentLocale,
  subscribeLocale,
} from "./locale-store";
import { LOCALE_STORAGE_KEY } from "./types";

describe("locale-store", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("defaults to 'vi' and validates supported locales", () => {
    expect(getCurrentLocale()).toBe("vi");
    expect(isSupportedLocale("vi")).toBe(true);
    expect(isSupportedLocale("en")).toBe(true);
    expect(isSupportedLocale("fr")).toBe(false);
    expect(isSupportedLocale(null)).toBe(false);
  });

  it("persists locale to localStorage, updates <html lang>, and notifies subscribers", () => {
    const listener = vi.fn();
    const unsubscribe = subscribeLocale(listener);

    setCurrentLocale("en");
    expect(getCurrentLocale()).toBe("en");
    expect(window.localStorage.getItem(LOCALE_STORAGE_KEY)).toBe("en");
    expect(document.documentElement.lang).toBe("en");
    expect(listener).toHaveBeenCalledWith("en");

    unsubscribe();
    setCurrentLocale("vi");
    expect(listener).toHaveBeenCalledTimes(1);
    expect(document.documentElement.lang).toBe("vi");
  });

  it("hydrates valid locale from localStorage and ignores invalid stored values", () => {
    window.localStorage.setItem(LOCALE_STORAGE_KEY, "en");
    expect(readStoredLocale()).toBe("en");
    expect(hydrateLocaleFromStorage()).toBe("en");
    expect(document.documentElement.lang).toBe("en");

    window.localStorage.setItem(LOCALE_STORAGE_KEY, "ja");
    expect(readStoredLocale()).toBe("vi");
    expect(hydrateLocaleFromStorage()).toBe("vi");
    expect(document.documentElement.lang).toBe("vi");
  });
});
