"use client";

import { useCallback, useState } from "react";
import { useI18n } from "./provider";
import type { Locale } from "./types";

/**
 * A message rendered for the locale active when it is displayed, not when the action that
 * produced it finished, so an open banner follows a later VI/EN switch.
 */
export type LocalizedText = (locale: Locale) => string;

/**
 * Banner/error state that stores a LocalizedText and returns it already resolved for the
 * current locale. The setter wraps the value because React treats a function passed to a
 * state setter as an updater.
 */
export function useLocalizedMessage(): [string | null, (message: LocalizedText | null) => void] {
  const { locale } = useI18n();
  const [message, setMessage] = useState<LocalizedText | null>(null);
  const set = useCallback((next: LocalizedText | null) => setMessage(() => next), []);
  return [message ? message(locale) : null, set];
}
