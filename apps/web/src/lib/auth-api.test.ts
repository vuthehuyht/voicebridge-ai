import { afterEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "./api-client";
import {
  AUTH_ERROR_CODE,
  confirmRegistration,
  forgotPassword,
  loginAdmin,
  loginHost,
  refreshHostSession,
  registerHost,
  resendOtp,
} from "./auth-api";

describe("auth-api", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("calls POST /api/v1/auth/register with HOST role default", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "CONFIRMATION_REQUIRED",
          email: "host@example.com",
          userSub: "sub-123",
        }),
        { status: 201, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await registerHost({
      fullName: "Host User",
      email: "host@example.com",
      password: "Password123!",
    });

    expect(res.userSub).toBe("sub-123");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/register",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({
          fullName: "Host User",
          email: "host@example.com",
          password: "Password123!",
          role: "HOST",
        }),
      })
    );
  });

  it("calls POST /api/v1/auth/confirm and returns status", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "CONFIRMED",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await confirmRegistration({
      email: "host@example.com",
      otpCode: "123456",
    });

    expect(res.status).toBe("CONFIRMED");
  });

  it("throws ApiError with RFC 7807 fields on 429 resend-otp", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "RATE_LIMIT_EXCEEDED",
            message: "Please wait 45 seconds",
            details: { retryAfter: 45 },
          },
        }),
        { status: 429, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(resendOtp({ email: "host@example.com" })).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      code: "RATE_LIMIT_EXCEEDED",
      message: "Please wait 45 seconds",
      details: { retryAfter: 45 },
    });
  });

  it("creates ApiError instance", () => {
    const err = new ApiError(409, "RESOURCE_CONFLICT", "Exists");
    expect(err).toBeInstanceOf(Error);
    expect(err.status).toBe(409);
  });

  it("calls POST /api/v1/auth/login and returns tokens and user profile", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          tokens: {
            accessToken: "acc-token",
            idToken: "id-token",
            refreshToken: "ref-token",
            expiresIn: 3600,
            tokenType: "Bearer",
          },
          user: {
            id: "user-1",
            email: "host@example.com",
            role: "HOST",
            status: "ACTIVE",
            fullName: "Host User",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            timezone: "Asia/Ho_Chi_Minh",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await loginHost({
      email: "host@example.com",
      password: "Password123!",
    });

    expect(res.tokens.accessToken).toBe("acc-token");
    expect(res.user.email).toBe("host@example.com");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/login",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({
          email: "host@example.com",
          password: "Password123!",
        }),
      })
    );
  });

  it("calls POST /api/v1/auth/refresh with credentials include", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          tokens: {
            accessToken: "new-acc",
            idToken: "new-id",
            refreshToken: null,
            expiresIn: 3600,
            tokenType: "Bearer",
          },
          user: {
            id: "user-1",
            email: "host@example.com",
            role: "HOST",
            status: "ACTIVE",
            fullName: "Host User",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            timezone: "Asia/Ho_Chi_Minh",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await refreshHostSession();
    expect(res.tokens.accessToken).toBe("new-acc");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/refresh",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
      })
    );
  });

  it("calls POST /api/v1/auth/forgot-password and returns OTP_SENT payload", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "OTP_SENT",
          email: "host@example.com",
          message:
            "If an active account exists for this email, a password reset code has been sent.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await forgotPassword({ email: "host@example.com" });

    expect(res.status).toBe("OTP_SENT");
    expect(res.email).toBe("host@example.com");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/forgot-password",
      expect.objectContaining({
        method: "POST",
        body: JSON.stringify({ email: "host@example.com" }),
      })
    );
  });

  it("throws ApiError with retryAfter on 429 forgot-password", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "RATE_LIMIT_EXCEEDED",
            message: "Too many password reset requests.",
            details: { retryAfter: 600 },
          },
        }),
        { status: 429, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(forgotPassword({ email: "host@example.com" })).rejects.toMatchObject({
      name: "ApiError",
      status: 429,
      code: AUTH_ERROR_CODE.RATE_LIMIT_EXCEEDED,
      details: { retryAfter: 600 },
    });
  });

  it("exports canonical auth error code constants", () => {
    expect(AUTH_ERROR_CODE).toEqual({
      DISPOSABLE_EMAIL_BLOCKED: "DISPOSABLE_EMAIL_BLOCKED",
      RATE_LIMIT_EXCEEDED: "RATE_LIMIT_EXCEEDED",
      ACCOUNT_RE_REGISTRATION_COOLDOWN: "ACCOUNT_RE_REGISTRATION_COOLDOWN",
    });
  });

  it("throws ApiError on 503 forgot-password", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "SERVICE_UNAVAILABLE",
            message: "Rate limit store is temporarily unavailable",
          },
        }),
        { status: 503, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(forgotPassword({ email: "host@example.com" })).rejects.toMatchObject({
      name: "ApiError",
      status: 503,
      code: "SERVICE_UNAVAILABLE",
    });
  });

  it("calls POST /api/v1/auth/admin/login with credentials include and returns ADMIN user", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          tokens: {
            accessToken: "adm-acc",
            idToken: "adm-id",
            refreshToken: null,
            expiresIn: 3600,
            tokenType: "Bearer",
          },
          user: {
            id: "adm-1",
            email: "admin@example.com",
            role: "ADMIN",
            status: "ACTIVE",
            fullName: "System Admin",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            timezone: "UTC",
          },
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const res = await loginAdmin({
      email: "admin@example.com",
      password: "Password123!",
      rememberMe: true,
    });

    expect(res.user.role).toBe("ADMIN");
    expect(res.tokens.accessToken).toBe("adm-acc");
    expect(fetchMock).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/auth/admin/login",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        body: JSON.stringify({
          email: "admin@example.com",
          password: "Password123!",
          rememberMe: true,
        }),
      })
    );
  });

  it("throws ApiError on 403 ADMIN_ACCESS_REQUIRED from admin login", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: {
            code: "ADMIN_ACCESS_REQUIRED",
            message: "Admin privileges required",
          },
        }),
        { status: 403, headers: { "Content-Type": "application/json" } }
      )
    );

    await expect(
      loginAdmin({
        email: "host@example.com",
        password: "Password123!",
      })
    ).rejects.toMatchObject({
      name: "ApiError",
      status: 403,
      code: "ADMIN_ACCESS_REQUIRED",
    });
  });
});
