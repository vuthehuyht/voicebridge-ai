import { afterEach, describe, expect, it } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "../i18n/locale-store";
import { ERROR_CODES, WS_CONTROL_EVENTS, WS_CONTROL_REASONS } from "./error-codes";
import {
  ERROR_MESSAGES_EN,
  ERROR_MESSAGES_VI,
  formatRetryAfterEn,
  formatRetryAfterVi,
  readRetryAfterSeconds,
  translateErrorCode,
  translateWsControlEvent,
} from "./error-messages";

describe("error-messages registry", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("covers every key in ERROR_CODES with non-empty VI and EN translations", () => {
    for (const code of Object.values(ERROR_CODES)) {
      const viFormatter = ERROR_MESSAGES_VI[code];
      const enFormatter = ERROR_MESSAGES_EN[code];
      expect(viFormatter, `Missing VI translation for ${code}`).toBeDefined();
      expect(enFormatter, `Missing EN translation for ${code}`).toBeDefined();
      const renderedVi = typeof viFormatter === "function" ? viFormatter({}) : viFormatter;
      const renderedEn = typeof enFormatter === "function" ? enFormatter({}) : enFormatter;
      expect(renderedVi.trim().length, `Empty VI translation for ${code}`).toBeGreaterThan(0);
      expect(renderedEn.trim().length, `Empty EN translation for ${code}`).toBeGreaterThan(0);
    }
  });

  it("formats retryAfter durations cleanly in vi and en", () => {
    expect(formatRetryAfterVi(45)).toBe("45 giây");
    expect(formatRetryAfterVi(60)).toBe("1 phút");
    expect(formatRetryAfterVi(90)).toBe("1 phút 30 giây");
    expect(formatRetryAfterVi(0.2)).toBe("1 giây");

    expect(formatRetryAfterEn(1)).toBe("1 second");
    expect(formatRetryAfterEn(45)).toBe("45 seconds");
    expect(formatRetryAfterEn(60)).toBe("1 minute");
    expect(formatRetryAfterEn(125)).toBe("2 minutes 5 seconds");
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
      translateErrorCode(ERROR_CODES.PROMO_PREVIEW_RATE_LIMITED, { retryAfter: 45 }, "Fallback")
    ).toContain("45 giây");
    expect(
      translateErrorCode(ERROR_CODES.PROMO_PREVIEW_RATE_LIMITED, undefined, "Fallback")
    ).toContain("ít phút");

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
      translateWsControlEvent("ERROR", undefined, ERROR_CODES.BACKFILL_OUT_OF_RANGE, "Fallback")
    ).toContain("khoảng mất kết nối");

    expect(
      translateWsControlEvent("ERROR", undefined, "UNKNOWN_WS_ERR", "Fallback WS")
    ).toBe("Fallback WS");
  });

  it("switches REST and WS translations automatically when active locale changes to 'en'", () => {
    setCurrentLocale("en");

    expect(
      translateErrorCode(ERROR_CODES.RATE_LIMIT_EXCEEDED, { retryAfter: 90 }, "Fallback")
    ).toContain("1 minute 30 seconds");

    expect(
      translateErrorCode(
        ERROR_CODES.INSUFFICIENT_CREDITS_TO_OPEN_ROOM,
        { requiredCredits: "138.00", availableCredits: "50.00" },
        "Fallback"
      )
    ).toContain("minimum 138.00 Cr required, 50.00 Cr available");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.ROOM_AUTO_PAUSED,
        WS_CONTROL_REASONS.SILENCE_TIMEOUT
      )
    ).toContain("15 minutes of silence");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.GRACEFUL_DEGRADATION,
        WS_CONTROL_REASONS.LOW_BALANCE
      )
    ).toContain("TTS audio paused");

    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.QUOTA_EXHAUSTED,
        WS_CONTROL_REASONS.DURATION_LIMIT
      )
    ).toContain("15-minute limit");

    expect(
      translateErrorCode("UNKNOWN_ERR", undefined, "Fallback")
    ).toBe("Fallback");
    expect(
      translateWsControlEvent("ERROR", undefined, ERROR_CODES.UNSUPPORTED_LANGUAGE)
    ).toBe("The selected language is not supported.");

    expect(
      translateErrorCode(ERROR_CODES.PASSCODE_RATE_LIMITED, { retryAfter: 30 }, "Fallback")
    ).toContain("30 seconds");
    expect(
      translateErrorCode(ERROR_CODES.ROOM_CAPACITY_EXCEEDED, { maxListeners: 50 }, "Fallback")
    ).toContain("50 listeners");
    expect(
      translateErrorCode(ERROR_CODES.UPGRADE_REQUIRED, { requiredPlan: "BUSINESS" }, "Fallback")
    ).toContain("BUSINESS");
    expect(
      translateErrorCode(
        ERROR_CODES.INSUFFICIENT_CREDITS_TO_RESUME,
        { requiredCredits: "10.00", availableCredits: "2.50" },
        "Fallback"
      )
    ).toContain("10.00 Cr required, 2.50 Cr available");
    expect(
      translateWsControlEvent(
        WS_CONTROL_EVENTS.QUOTA_EXHAUSTED,
        WS_CONTROL_REASONS.ZERO_CREDITS
      )
    ).toContain("0.00 Cr");
  });
});
