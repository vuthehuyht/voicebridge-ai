import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { DashboardHeader } from "./dashboard-header";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("next/link", () => ({
  default: ({
    href,
    onClick,
    children,
    ...props
  }: React.AnchorHTMLAttributes<HTMLAnchorElement> & { href: string }) => (
    <a
      href={href}
      onClick={(event) => {
        // Prevent jsdom "Not implemented: navigation" noise while still running link onClick.
        event.preventDefault();
        onClick?.(event);
      }}
      {...props}
    >
      {children}
    </a>
  ),
}));

describe("DashboardHeader", () => {
  it("links account dropdown billing item directly to /dashboard/billing and closes menu on click", () => {
    render(<DashboardHeader userName="Pro Host" userEmail="host@example.com" />);

    fireEvent.click(screen.getByRole("button", { name: /mở menu tài khoản/i }));

    const billingLink = screen.getByRole("menuitem", { name: /thanh toán & gói credit/i });
    expect(billingLink).toHaveAttribute("href", "/dashboard/billing");
    expect(screen.getByRole("menuitem", { name: /hồ sơ cá nhân/i })).toHaveAttribute(
      "href",
      "/dashboard/profile"
    );
    expect(screen.getByRole("menuitem", { name: /cài đặt/i })).toHaveAttribute(
      "href",
      "/dashboard/settings"
    );

    fireEvent.click(billingLink);
    expect(screen.queryByRole("menu", { name: /menu tài khoản/i })).toBeNull();
  });

  it("renders a colored plan badge in the dropdown header matching the current plan", () => {
    const { rerender } = render(
      <DashboardHeader userName="Pro Host" userEmail="host@example.com" planCode="PRO" />
    );
    fireEvent.click(screen.getByRole("button", { name: /mở menu tài khoản/i }));
    expect(screen.getByText("Pro")).toHaveClass("text-indigo-700");

    rerender(
      <DashboardHeader userName="Free Host" userEmail="host@example.com" planCode="FREE" />
    );
    expect(screen.getByText("Free")).toHaveClass("text-slate-700");
  });

  it("falls back to the Free badge when no plan code is provided", () => {
    render(<DashboardHeader userName="New Host" userEmail="host@example.com" />);
    fireEvent.click(screen.getByRole("button", { name: /mở menu tài khoản/i }));
    expect(screen.getByText("Free")).toHaveClass("text-slate-700");
  });

  describe("i18n switching", () => {
    afterEach(() => {
      resetLocaleStoreForTests();
    });

    it("switches header menu labels to English when EN is selected", () => {
      render(
        <I18nProvider>
          <DashboardHeader userName="Pro Host" userEmail="host@example.com" planCode="PRO" />
        </I18nProvider>
      );

      fireEvent.click(screen.getByRole("button", { name: "English" }));
      fireEvent.click(screen.getByRole("button", { name: /open account menu/i }));

      expect(screen.getByRole("menuitem", { name: "Profile" })).toBeInTheDocument();
      expect(screen.getByRole("menuitem", { name: "Settings" })).toBeInTheDocument();
      expect(screen.getByRole("menuitem", { name: /Sign out$/i })).toBeInTheDocument();
    });
  });

  it("uses full-width container instead of max-w-7xl when fullWidth is true", () => {
    const { container } = render(
      <DashboardHeader userName="Pro Host" userEmail="host@example.com" fullWidth={true} />
    );
    const inner = container.querySelector("header > div");
    expect(inner).toHaveClass("w-full");
    expect(inner).not.toHaveClass("max-w-7xl");
  });

  it("shows Admin Portal link in account menu only when isAdmin is true", () => {
    setCurrentLocale("en");
    const { rerender } = render(
      <I18nProvider>
        <DashboardHeader userName="Host" userEmail="host@example.com" isAdmin={false} />
      </I18nProvider>
    );
    fireEvent.click(screen.getByRole("button", { name: /open account menu/i }));
    expect(screen.queryByRole("menuitem", { name: "Admin Portal" })).not.toBeInTheDocument();

    rerender(
      <I18nProvider>
        <DashboardHeader userName="Admin" userEmail="adm@example.com" isAdmin={true} />
      </I18nProvider>
    );
    const adminLink = screen.getByRole("menuitem", { name: "Admin Portal" });
    expect(adminLink).toHaveAttribute("href", "/admin");
  });
});
