import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import type { UserMe } from "@/lib/user-api";
import { AdminShell } from "./admin-shell";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin",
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
});
