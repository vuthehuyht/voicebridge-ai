import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-base";
import { loginAdmin } from "@/lib/auth-api";
import type { AuthSession } from "@/lib/auth-storage";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminLoginPage from "./page";

const replaceMock = vi.fn();
let mockNextParam: string | null = "/admin/payments";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
  useSearchParams: () => ({
    get: (key: string) => (key === "next" ? mockNextParam : null),
  }),
}));

const getAuthSessionMock = vi.fn<() => AuthSession | null>(() => null);
const saveAuthSessionMock = vi.fn();
vi.mock("@/lib/auth-storage", () => ({
  getAuthSession: () => getAuthSessionMock(),
  saveAuthSession: (...args: unknown[]) => saveAuthSessionMock(...args),
}));

vi.mock("@/lib/auth-refresh", () => ({
  silentRefreshSession: vi.fn().mockResolvedValue(null),
}));

vi.mock("@/lib/auth-api", () => ({
  loginAdmin: vi.fn(),
}));

describe("AdminLoginPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    mockNextParam = "/admin/payments";
    getAuthSessionMock.mockReturnValue(null);
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("rejects non-ADMIN user response without saving session", async () => {
    vi.mocked(loginAdmin).mockResolvedValue({
      tokens: { accessToken: "t", idToken: "i", expiresIn: 3600, tokenType: "Bearer" },
      user: {
        id: "u1",
        email: "host@example.com",
        role: "HOST",
        status: "ACTIVE",
        fullName: "Host",
        defaultSourceLang: "vi-VN",
        defaultTargetLangs: ["en-US"],
        timezone: "UTC",
      },
    });

    render(
      <I18nProvider>
        <AdminLoginPage />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Admin Email"), {
      target: { value: "host@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "Password123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In to Admin" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /does not have System Administrator privileges/i
    );
    expect(saveAuthSessionMock).not.toHaveBeenCalled();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it("saves session and redirects active ADMIN to safe next route", async () => {
    vi.mocked(loginAdmin).mockResolvedValue({
      tokens: { accessToken: "adm-tok", idToken: "adm-id", expiresIn: 3600, tokenType: "Bearer" },
      user: {
        id: "adm1",
        email: "admin@example.com",
        role: "ADMIN",
        status: "ACTIVE",
        fullName: "Admin",
        defaultSourceLang: "vi-VN",
        defaultTargetLangs: ["en-US"],
        timezone: "UTC",
      },
    });

    render(
      <I18nProvider>
        <AdminLoginPage />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Admin Email"), {
      target: { value: "admin@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "Password123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In to Admin" }));

    await waitFor(() => {
      expect(saveAuthSessionMock).toHaveBeenCalled();
      expect(replaceMock).toHaveBeenCalledWith("/admin/payments");
    });
  });

  it("shows validation alert when submitting empty email or password", async () => {
    render(
      <I18nProvider>
        <AdminLoginPage />
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Sign In to Admin" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please enter both email and password."
    );
    expect(loginAdmin).not.toHaveBeenCalled();
  });

  it("displays ApiError message when backend returns 403 ADMIN_ACCESS_REQUIRED", async () => {
    vi.mocked(loginAdmin).mockRejectedValueOnce(
      new ApiError(403, "ADMIN_ACCESS_REQUIRED", "Admin role required")
    );

    render(
      <I18nProvider>
        <AdminLoginPage />
      </I18nProvider>
    );

    fireEvent.change(screen.getByLabelText("Admin Email"), {
      target: { value: "host@example.com" },
    });
    fireEvent.change(screen.getByLabelText("Password"), {
      target: { value: "Password123!" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Sign In to Admin" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "System administrator privileges (ADMIN) are required to access this area."
    );
    expect(saveAuthSessionMock).not.toHaveBeenCalled();
    expect(replaceMock).not.toHaveBeenCalled();
  });

  it.each(["//evil.com", "/admin-other", "/admin/login", "/dashboard"])(
    "falls back to /admin when next param is unsafe (%s)",
    async (unsafeNext) => {
      mockNextParam = unsafeNext;
      vi.mocked(loginAdmin).mockResolvedValueOnce({
        tokens: { accessToken: "adm-tok", idToken: "adm-id", expiresIn: 3600, tokenType: "Bearer" },
        user: {
          id: "adm1",
          email: "admin@example.com",
          role: "ADMIN",
          status: "ACTIVE",
          fullName: "Admin",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "UTC",
        },
      });

      render(
        <I18nProvider>
          <AdminLoginPage />
        </I18nProvider>
      );

      fireEvent.change(screen.getByLabelText("Admin Email"), {
        target: { value: "admin@example.com" },
      });
      fireEvent.change(screen.getByLabelText("Password"), {
        target: { value: "Password123!" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Sign In to Admin" }));

      await waitFor(() => {
        expect(replaceMock).toHaveBeenCalledWith("/admin");
      });
    }
  );

  it("auto-redirects to safeNext when active ADMIN session already exists", async () => {
    getAuthSessionMock.mockReturnValue({
      tokens: { accessToken: "adm-tok", idToken: "adm-id", expiresIn: 3600, tokenType: "Bearer" },
      user: {
        id: "adm1",
        email: "admin@example.com",
        role: "ADMIN",
        status: "ACTIVE",
        fullName: "Admin",
        defaultSourceLang: "vi-VN",
        defaultTargetLangs: ["en-US"],
        timezone: "UTC",
      },
    });

    render(
      <I18nProvider>
        <AdminLoginPage />
      </I18nProvider>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/admin/payments");
    });
  });
});
