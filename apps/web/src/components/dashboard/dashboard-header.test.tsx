import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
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
});
