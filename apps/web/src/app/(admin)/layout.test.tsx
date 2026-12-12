import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminLayout from "./layout";

const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: replaceMock }),
  usePathname: () => "/admin",
}));

const getAuthSessionMock = vi.fn();
const silentRefreshSessionMock = vi.fn();
let sessionListener: ((session: unknown) => void) | null = null;
const subscribeAuthSessionMock = vi.fn((listener: (session: unknown) => void) => {
  sessionListener = listener;
  return () => {
    sessionListener = null;
  };
});
const getMeMock = vi.fn();

vi.mock("@/lib/auth-storage", () => ({
  getAuthSession: () => getAuthSessionMock(),
}));

vi.mock("@/lib/auth-refresh", () => ({
  getRefreshLeadDelayMs: () => 999_999,
  silentRefreshSession: () => silentRefreshSessionMock(),
  subscribeAuthSession: (listener: (session: unknown) => void) =>
    subscribeAuthSessionMock(listener),
}));

vi.mock("@/lib/user-api", () => ({
  getMe: () => getMeMock(),
}));

describe("AdminLayout (AdminGuard)", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("redirects unauthenticated users to /admin/login", async () => {
    getAuthSessionMock.mockReturnValue(null);
    silentRefreshSessionMock.mockResolvedValue(null);

    render(
      <I18nProvider>
        <AdminLayout>
          <div>Secret Admin Content</div>
        </AdminLayout>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/admin/login?next=%2Fadmin");
    });
    expect(screen.queryByText("Secret Admin Content")).not.toBeInTheDocument();
  });

  it("redirects regular HOST users to /dashboard", async () => {
    getAuthSessionMock.mockReturnValue({
      tokens: { accessToken: "tok", idToken: "id", expiresIn: 3600, tokenType: "Bearer" },
      user: { id: "u1", email: "host@example.com", role: "HOST", status: "ACTIVE", fullName: "Host" },
    });
    getMeMock.mockResolvedValue({
      id: "u1",
      email: "host@example.com",
      role: "HOST",
      status: "ACTIVE",
      fullName: "Host",
    });

    render(
      <I18nProvider>
        <AdminLayout>
          <div>Secret Admin Content</div>
        </AdminLayout>
      </I18nProvider>
    );

    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/dashboard");
    });
    expect(screen.queryByText("Secret Admin Content")).not.toBeInTheDocument();
  });

  it("renders AdminShell and children for active ADMIN users", async () => {
    getAuthSessionMock.mockReturnValue({
      tokens: { accessToken: "tok", idToken: "id", expiresIn: 3600, tokenType: "Bearer" },
      user: { id: "adm1", email: "adm@example.com", role: "ADMIN", status: "ACTIVE", fullName: "Admin" },
    });
    getMeMock.mockResolvedValue({
      id: "adm1",
      email: "adm@example.com",
      role: "ADMIN",
      status: "ACTIVE",
      fullName: "Admin",
    });

    render(
      <I18nProvider>
        <AdminLayout>
          <div>Secret Admin Content</div>
        </AdminLayout>
      </I18nProvider>
    );

    expect(await screen.findByText("Secret Admin Content")).toBeInTheDocument();
    expect(screen.getByText("VoiceBridgeAI Admin")).toBeInTheDocument();
    expect(replaceMock).not.toHaveBeenCalled();

    // Demoting role via session update immediately redirects back to /dashboard.
    sessionListener?.({
      tokens: { accessToken: "tok2", idToken: "id2", expiresIn: 3600, tokenType: "Bearer" },
      user: { id: "adm1", email: "adm@example.com", role: "HOST", status: "ACTIVE", fullName: "Admin" },
    });
    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/dashboard");
    });

    // Clearing session via logout redirects to /admin/login.
    sessionListener?.(null);
    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/admin/login?next=%2Fadmin");
    });
  });

  it("redirects suspended ADMIN or getMe failures to /dashboard", async () => {
    getAuthSessionMock.mockReturnValue({
      tokens: { accessToken: "tok", idToken: "id", expiresIn: 3600, tokenType: "Bearer" },
      user: { id: "adm1", email: "adm@example.com", role: "ADMIN", status: "SUSPENDED", fullName: "Admin" },
    });
    getMeMock.mockResolvedValueOnce({
      id: "adm1",
      email: "adm@example.com",
      role: "ADMIN",
      status: "SUSPENDED",
      fullName: "Admin",
    });

    const { unmount } = render(
      <I18nProvider>
        <AdminLayout>
          <div>Secret Admin Content</div>
        </AdminLayout>
      </I18nProvider>
    );
    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/dashboard");
    });
    unmount();

    replaceMock.mockClear();
    getMeMock.mockRejectedValueOnce(new Error("403"));
    render(
      <I18nProvider>
        <AdminLayout>
          <div>Secret Admin Content</div>
        </AdminLayout>
      </I18nProvider>
    );
    await waitFor(() => {
      expect(replaceMock).toHaveBeenCalledWith("/dashboard");
    });
  });
});
