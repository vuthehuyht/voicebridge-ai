/**
 * Session-relative subtitle timestamps (spec 04 §3.2 `startTimeMs` / `endTimeMs`).
 *
 * The server computes these as milliseconds since the room session started, already
 * corrected for the Host machine's clock drift, so the UI must never derive a label from the
 * wall-clock `ts` field.
 */

const MS_PER_SECOND = 1000;
const SECONDS_PER_HOUR = 3600;

/** Read an optional millisecond value from an untyped server payload. */
export function parseOptionalMs(value: unknown): number | null {
  if (value === null || value === undefined || typeof value === "boolean") {
    return null;
  }
  const parsed = Number(value);
  return Number.isFinite(parsed) && parsed >= 0 ? Math.floor(parsed) : null;
}

/**
 * Format elapsed session time as `mm:ss` below one hour and `h:mm:ss` from one hour on.
 * Returns `undefined` when the server did not provide a time (e.g. legacy records).
 */
export function formatSessionElapsed(ms: number | null | undefined): string | undefined {
  if (ms === null || ms === undefined || !Number.isFinite(ms) || ms < 0) {
    return undefined;
  }
  const totalSeconds = Math.floor(ms / MS_PER_SECOND);
  const hours = Math.floor(totalSeconds / SECONDS_PER_HOUR);
  const minutes = Math.floor((totalSeconds % SECONDS_PER_HOUR) / 60);
  const seconds = totalSeconds % 60;
  const ss = String(seconds).padStart(2, "0");
  if (hours > 0) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${ss}`;
  }
  return `${String(minutes).padStart(2, "0")}:${ss}`;
}

const SESSION_CLOCK_RE = /^(\d{1,2}):(\d{2})(?::(\d{2}))?$/;

/**
 * Parse a `mm:ss` or `h:mm:ss` session clock label back into milliseconds.
 * Inverse of `formatSessionElapsed` for valid non-negative labels; returns `null` otherwise.
 */
export function parseSessionClock(label: string): number | null {
  const match = SESSION_CLOCK_RE.exec(label.trim());
  if (!match) {
    return null;
  }
  const hasHours = match[3] !== undefined;
  const hours = hasHours ? Number(match[1]) : 0;
  const minutes = Number(hasHours ? match[2] : match[1]);
  const seconds = Number(hasHours ? match[3] : match[2]);
  if (minutes >= 60 || seconds >= 60) {
    return null;
  }
  return (hours * SECONDS_PER_HOUR + minutes * 60 + seconds) * MS_PER_SECOND;
}
