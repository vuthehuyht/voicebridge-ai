import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError, apiErrorMessage, getApiBaseUrl, getWsBaseUrl } from "./api-base";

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
  it("returns the server message for ApiError", () => {
    expect(apiErrorMessage(new ApiError(400, "BAD", "Mã không hợp lệ"), "fallback")).toBe(
      "Mã không hợp lệ"
    );
  });

  it("returns the fallback for any other error", () => {
    expect(apiErrorMessage(new Error("network"), "Vui lòng thử lại.")).toBe("Vui lòng thử lại.");
    expect(apiErrorMessage(undefined, "Vui lòng thử lại.")).toBe("Vui lòng thử lại.");
  });
});
