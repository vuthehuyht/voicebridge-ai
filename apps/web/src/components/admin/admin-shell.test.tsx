import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import type { UserMe } from "@/lib/user-api";
import { AdminShell } from "./admin-shell";

const replaceMock = vi.fn();

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin",
  useRouter: () => ({ replace: replaceMock }),
}));

const clearAuthSessionMock = vi.fn();
vi.mock("@/lib/auth-storage", () => ({
  clearAuthSession: () => clearAuthSessionMock(),
}));

const signOutSessionMock = vi.fn().mockResolvedValue(undefined);
vi.mock("@/lib/auth-logout", () => ({
  signOutSession: (...args: unknown[]) => signOutSessionMock(...args),
}));

const mockAdmin: UserMe = {
  id: "adm-1",
  email: "admin@voicebridge.ai",
  role: "ADMIN",
  status: "ACTIVE",
  fullName: "System Admin",
  phoneNumber: null,
  bio: null,
  avatarUrl: null,
  timezone: "UTC",
  defaultSourceLang: "vi-VN",
  defaultTargetLangs: ["en-US"],
  companyName: null,
  taxCode: null,
  companyAddress: null,
  preferences: {},
  wallet: null,
};

describe("AdminShell", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    signOutSessionMock.mockResolvedValue(undefined);
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders admin branding, email, overview link, and upcoming sections", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AdminShell adminUser={mockAdmin}>
          <div>Overview Body</div>
        </AdminShell>
      </I18nProvider>
    );

    expect(screen.getByText("VoiceBridgeAI Admin")).toBeInTheDocument();
    expect(screen.getByText("admin@voicebridge.ai")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Executive Overview" })).toHaveAttribute(
      "href",
      "/admin"
    );
    expect(screen.getByRole("link", { name: "Host Dashboard" })).toHaveAttribute(
      "href",
      "/dashboard"
    );
    expect(screen.getByRole("link", { name: "Hosts 360°" })).toHaveAttribute(
      "href",
      "/admin/hosts"
    );
    expect(screen.getByRole("link", { name: "Plans & Pricing" })).toHaveAttribute(
      "href",
      "/admin/plans-pricing"
    );
    expect(screen.getByRole("link", { name: "Payments & Refunds" })).toHaveAttribute(
      "href",
      "/admin/payments"
    );
    expect(screen.getByRole("link", { name: "Promo Codes" })).toHaveAttribute(
      "href",
      "/admin/promos"
    );
    expect(screen.getByRole("link", { name: "Live Ops & Audit" })).toHaveAttribute(
      "href",
      "/admin/operations"
    );
    expect(screen.getByText("Overview Body")).toBeInTheDocument();
  });

  it("renders the menu in a sidebar landmark and marks only the active item", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AdminShell adminUser={mockAdmin}>
          <div>Overview Body</div>
        </AdminShell>
      </I18nProvider>
    );

    const nav = screen.getByRole("navigation");
    expect(nav.closest("aside")).not.toBeNull();
    expect(screen.getByRole("link", { name: "Executive Overview" })).toHaveAttribute(
      "aria-current",
      "page"
    );
    expect(screen.getByRole("link", { name: "Promo Codes" })).not.toHaveAttribute(
      "aria-current"
    );
  });

  it("signs out admin user and redirects to /admin/login", async () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AdminShell adminUser={mockAdmin}>
          <div>Overview Body</div>
        </AdminShell>
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => {
      expect(signOutSessionMock).toHaveBeenCalledTimes(1);
      expect(clearAuthSessionMock).toHaveBeenCalled();
      expect(replaceMock).toHaveBeenCalledWith("/admin/login");
    });
  });

  it("keeps session and shows alert when signOutSession fails", async () => {
    signOutSessionMock.mockRejectedValueOnce(new Error("network"));
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AdminShell adminUser={mockAdmin}>
          <div>Overview Body</div>
        </AdminShell>
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Unable to sign out right now. Please try again."
    );
    expect(clearAuthSessionMock).not.toHaveBeenCalled();
    expect(replaceMock).not.toHaveBeenCalled();
  });
});
