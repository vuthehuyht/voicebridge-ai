import { afterEach, describe, expect, it, vi } from "vitest";
import { getApiBaseUrl, getWsBaseUrl } from "./api-base";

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
