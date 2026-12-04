import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";
import type { Locale } from "./i18n/types";

/**
 * Merges class names safely with tailwind-merge and clsx
 */
export function cn(...inputs: ClassValue[]): string {
  return twMerge(clsx(inputs));
}

/**
 * Safely parses a decimal string or number from API payloads into a finite number.
 * Returns fallback for null, undefined, blank strings, NaN, or non-finite values.
 */
export function parseDecimalNumber(
  value?: string | number | null,
  fallback = 0
): number {
  if (value === null || value === undefined) {
    return fallback;
  }
  if (typeof value === "string" && value.trim() === "") {
    return fallback;
  }
  const parsed = typeof value === "number" ? value : Number(value);
  return Number.isFinite(parsed) ? parsed : fallback;
}

/**
 * Formats a wallet amount in Credits (e.g. 1800 -> "1.800 Cr"). Wallet amounts are
 * always Credits; USD/VND only appear as the payment price of a top-up.
 */
export function formatCredits(amount: number): string {
  return `${new Intl.NumberFormat("vi-VN", { maximumFractionDigits: 2 }).format(amount)} Cr`;
}

/**
 * Formats a currency amount into USD ($48.50) or VND (1,235,000 ₫)
 */
export function formatCurrency(amount: number, currency: "USD" | "VND" = "USD"): string {
  if (currency === "USD") {
    return new Intl.NumberFormat("en-US", {
      style: "currency",
      currency: "USD",
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    }).format(amount);
  }

  return new Intl.NumberFormat("vi-VN", {
    style: "currency",
    currency: "VND",
    maximumFractionDigits: 0,
  }).format(amount);
}

/**
 * Formats duration in seconds into mm:ss or hh:mm:ss format
 */
export function formatDuration(seconds: number): string {
  if (seconds < 0) seconds = 0;
  const hrs = Math.floor(seconds / 3600);
  const mins = Math.floor((seconds % 3600) / 60);
  const secs = Math.floor(seconds % 60);

  if (hrs > 0) {
    return `${hrs.toString().padStart(2, "0")}:${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  }

  return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
}

function parseIsoDate(iso?: string | null): Date | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  return Number.isNaN(date.getTime()) ? null : date;
}

function toIntlLocale(locale: Locale): string {
  return locale === "en" ? "en-US" : "vi-VN";
}

/**
 * Formats an ISO timestamp as a calendar date in the active locale; null when missing/invalid.
 */
export function formatDate(iso?: string | null, locale: Locale = "vi"): string | null {
  const date = parseIsoDate(iso);
  return date
    ? date.toLocaleDateString(toIntlLocale(locale), {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
      })
    : null;
}

/**
 * Formats an ISO timestamp as a date and time in the active locale; "—" when missing/invalid.
 */
export function formatDateTime(iso?: string | null, locale: Locale = "vi"): string {
  const date = parseIsoDate(iso);
  return date
    ? date.toLocaleString(toIntlLocale(locale), {
        day: "2-digit",
        month: "2-digit",
        year: "numeric",
        hour: "2-digit",
        minute: "2-digit",
      })
    : "—";
}

/**
 * Formats an ISO timestamp as a vi-VN calendar date (dd/mm/yyyy); null when missing/invalid.
 */
export function formatDateVi(iso?: string | null): string | null {
  return formatDate(iso, "vi");
}

/**
 * Formats an ISO timestamp as a vi-VN date and time; "—" when missing/invalid.
 */
export function formatDateTimeVi(iso?: string | null): string {
  return formatDateTime(iso, "vi");
}
