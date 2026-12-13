import { translateErrorCode } from "./errors/error-messages";
import type { Locale } from "./i18n/types";

export interface ApiErrorPayload {
  error?: {
    code?: string;
    message?: string;
    details?: Record<string, unknown> | unknown[];
  };
  detail?: string | unknown[];
}

export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details?: Record<string, unknown> | unknown[];

  constructor(
    status: number,
    code: string,
    message: string,
    details?: Record<string, unknown> | unknown[]
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function getApiBaseUrl(): string {
  const configured = process.env.NEXT_PUBLIC_API_URL?.trim();
  if (configured) {
    return configured.replace(/\/+$/, "");
  }
  // In production behind ALB path routing (/api/* -> backend), use same-origin relative URLs
  // instead of hardcoding localhost:8000 at Docker build time.
  if (process.env.NODE_ENV === "production") {
    return "";
  }
  return "http://localhost:8000";
}

export function getWsBaseUrl(): string {
  const apiBase = getApiBaseUrl();
  if (apiBase) {
    return apiBase.replace(/^http:\/\//i, "ws://").replace(/^https:\/\//i, "wss://");
  }
  if (typeof window !== "undefined") {
    const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
    return `${protocol}//${window.location.host}`;
  }
  return "ws://localhost:8000";
}

/**
 * User-facing localized message for a failed API call: translates ApiError.code
 * (+ safe details) via the centralized i18n registry, falling back to `fallback`
 * for unknown codes or non-ApiError failures. Never exposes raw server debug messages.
 */
export function apiErrorMessage(
  error: unknown,
  fallback: string,
  locale?: Locale
): string {
  if (error instanceof ApiError) {
    return translateErrorCode(error.code, error.details, fallback, locale);
  }
  return fallback;
}
