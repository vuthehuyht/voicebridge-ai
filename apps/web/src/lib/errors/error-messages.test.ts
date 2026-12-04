import { describe, expect, it } from "vitest";
import { ERROR_CODES, WS_CONTROL_EVENTS, WS_CONTROL_REASONS } from "./error-codes";
import {
  ERROR_MESSAGES_VI,
  formatRetryAfterVi,
  readRetryAfterSeconds,
  translateErrorCode,
  translateWsControlEvent,
} from "./error-messages";

describe("error-messages registry", () => {
  it("covers every key in ERROR_CODES with a non-empty Vietnamese translation", () => {
    for (const code of Object.values(ERROR_CODES)) {
      const formatter = ERROR_MESSAGES_VI[code];
      expect(formatter, `Missing translation for ${code}`).toBeDefined();
      const rendered = typeof formatter === "function" ? formatter({}) : formatter;
      expect(rendered.trim().length, `Empty translation for ${code}`).toBeGreaterThan(0);
    }
  });

  it("formats retryAfter durations cleanly", () => {
    expect(formatRetryAfterVi(45)).toBe("45 giây");
    expect(formatRetryAfterVi(60)).toBe("1 phút");
    expect(formatRetryAfterVi(90)).toBe("1 phút 30 giây");
    expect(formatRetryAfterVi(0.2)).toBe("1 giây");
  });

  it("interpolates safe details for dynamic error codes and handles missing/array details", () => {
    expect(
      translateErrorCode(ERROR_CODES.RATE_LIMIT_EXCEEDED, { retryAfter: 90 }, "Fallback")
    ).toContain("1 phút 30 giây");
    expect(
      translateErrorCode(ERROR_CODES.RATE_LIMIT_EXCEEDED, ["ignored"], "Fallback")
    ).toContain("ít phút");

    expect(
      translateErrorCode(ERROR_CODES.PASSCODE_RATE_LIMITED, { retryAfter: 30 }, "Fallback")
    ).toContain("30 giây");

    expect(
      translateErrorCode(ERROR_CODES.UPGRADE_REQUIRED, { requiredPlan: "PRO" }, "Fallback")
    ).toContain("PRO");

    expect(
      translateErrorCode(ERROR_CODES.ROOM_CAPACITY_EXCEEDED, { maxListeners: 100 }, "Fallback")
    ).toContain("100");

    expect(
      translateErrorCode(
        ERROR_CODES.INSUFFICIENT_CREDITS_TO_OPEN_ROOM,
        { requiredCredits: "138.00", availableCredits: "50.00" },
        "Fallback"
      )
    ).toContain("138.00 Cr, hiện có 50.00 Cr");

    expect(
      translateErrorCode(
        ERROR_CODES.INSUFFICIENT_CREDITS_TO_RESUME,
        { requiredCredits: "10.00", availableCredits: "2.00" },
        "Fallback"
      )
    ).toContain("10.00 Cr, hiện có 2.00 Cr");
  });

  it("returns caller fallback for unknown, missing, or prototype error codes", () => {
    expect(translateErrorCode("UNKNOWN_FUTURE_CODE", undefined, "Lỗi mặc định")).toBe(
      "Lỗi mặc định"
    );
    expect(translateErrorCode(undefined, undefined, "Lỗi mặc định")).toBe("Lỗi mặc định");
    expect(translateErrorCode("toString", undefined, "Lỗi mặc định")).toBe("Lỗi mặc định");
    expect(translateErrorCode("constructor", undefined, "Lỗi mặc định")).toBe("Lỗi mặc định");
  });

  it("extracts positive finite retryAfter seconds safely", () => {
    expect(readRetryAfterSeconds({ retryAfter: 45.2 })).toBe(46);
    expect(readRetryAfterSeconds({ retryAfter: 0 })).toBeNull();
    expect(readRetryAfterSeconds({ retryAfter: -5 })).toBeNull();
    expect(readRetryAfterSeconds({ retryAfter: Number.NaN })).toBeNull();
    expect(readRetryAfterSeconds(["ignored"])).toBeNull();
  });

  it("translates WebSocket control events and ERROR codes", () => {
    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.ROOM_AUTO_PAUSED,
        WS_CONTROL_REASONS.SILENCE_TIMEOUT
      )
    ).toContain("15 phút");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.GRACEFUL_DEGRADATION,
        WS_CONTROL_REASONS.LOW_BALANCE
      )
    ).toContain("TTS");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.QUOTA_EXHAUSTED,
        WS_CONTROL_REASONS.DURATION_LIMIT
      )
    ).toContain("15 phút");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.QUOTA_EXHAUSTED,
        WS_CONTROL_REASONS.ZERO_CREDITS
      )
    ).toContain("0.00 Cr");

    expect(
      translateWsControlEvent("ERROR", undefined, ERROR_CODES.STT_STREAM_ERROR, "Fallback")
    ).toContain("nhận dạng giọng nói");

    expect(
      translateWsControlEvent("ERROR", undefined, "UNKNOWN_WS_ERR", "Fallback WS")
    ).toBe("Fallback WS");
  });
});
