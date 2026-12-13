import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiErrorMessage, getApiBaseUrl, getWsBaseUrl } from "./api-base";
import { ERROR_CODES } from "./errors/error-codes";

describe("api-base URL helpers", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  it("converts configured HTTP and HTTPS API URLs to WS and WSS WebSocket URLs", () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "http://localhost:8000/");
    expect(getApiBaseUrl()).toBe("http://localhost:8000");
    expect(getWsBaseUrl()).toBe("ws://localhost:8000");

    vi.stubEnv("NEXT_PUBLIC_API_URL", "https://api.example.com/");
    expect(getWsBaseUrl()).toBe("wss://api.example.com");
  });

  it("falls back to ws://localhost:8000 in non-production when env var is unset", () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    expect(getWsBaseUrl()).toBe("ws://localhost:8000");
  });
});

describe("apiErrorMessage", () => {
  it("translates known ApiError codes to Vietnamese instead of exposing raw server message", () => {
    const err = new ApiError(
      409,
      ERROR_CODES.EMAIL_ALREADY_REGISTERED,
      "Raw English debug message from backend"
    );
    const msg = apiErrorMessage(err, "Lỗi mặc định");
    expect(msg).not.toBe("Raw English debug message from backend");
    expect(msg).toContain("Email này đã được đăng ký");
  });

  it("interpolates safe details for known ApiError codes", () => {
    const err = new ApiError(429, ERROR_CODES.RATE_LIMIT_EXCEEDED, "Rate limited", {
      retryAfter: 120,
    });
    expect(apiErrorMessage(err, "Lỗi mặc định")).toContain("2 phút");
  });

  it("returns caller fallback for unknown ApiError codes (never raw English message)", () => {
    const err = new ApiError(400, "SOME_UNKNOWN_CODE", "Internal Cognito error");
    expect(apiErrorMessage(err, "Thao tác thất bại")).toBe("Thao tác thất bại");
  });

  it("returns caller fallback for non-ApiError values", () => {
    expect(apiErrorMessage(new Error("Network failed"), "Mất kết nối")).toBe("Mất kết nối");
    expect(apiErrorMessage("boom", "Mất kết nối")).toBe("Mất kết nối");
    expect(apiErrorMessage(null, "Mất kết nối")).toBe("Mất kết nối");
  });

  it("forwards explicit locale override to translateErrorCode", () => {
    const err = new ApiError(401, "INVALID_LISTENER_TOKEN", "bad token");
    expect(apiErrorMessage(err, "Fallback", "en")).toContain("listener session");
    expect(apiErrorMessage(err, "Fallback", "vi")).toContain("Phiên tham gia phòng nghe");
  });
});
