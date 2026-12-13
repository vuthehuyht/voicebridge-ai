import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import DashboardLayout from "./layout";

let mockPathname = "/dashboard";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
  usePathname: () => mockPathname,
}));

vi.mock("@/lib/auth-refresh", () => ({
  getRefreshLeadDelayMs: () => 999_999,
  silentRefreshSession: vi.fn(),
  subscribeAuthSession: (listener: (s: unknown) => void) => {
    listener(FAKE_SESSION);
    return () => {};
  },
}));

const FAKE_SESSION = {
  tokens: { accessToken: "tok", idToken: "idtok", expiresIn: 3600, tokenType: "Bearer" },
  user: {
    id: "host-1",
    email: "host@example.com",
    role: "HOST",
    status: "ACTIVE",
    fullName: "Pro Host",
    avatarUrl: null,
    defaultSourceLang: null,
    defaultTargetLangs: [],
    timezone: "Asia/Ho_Chi_Minh",
  },
  expiresAt: Date.now() + 3_600_000,
};

vi.mock("@/lib/auth-storage", () => ({
  getAuthSession: () => FAKE_SESSION,
}));

const getMeMock = vi.fn();
vi.mock("@/lib/user-api", () => ({
  getMe: () => getMeMock(),
}));

vi.mock("@/components/dashboard/dashboard-header", () => ({
  DashboardHeader: ({
    planCode,
    isAdmin,
    fullWidth,
  }: {
    planCode?: string | null;
    isAdmin?: boolean;
    fullWidth?: boolean;
  }) => (
    <div
      data-testid="dashboard-header"
      data-full-width={String(Boolean(fullWidth))}
      data-is-admin={String(Boolean(isAdmin))}
    >
      plan:{planCode ?? "none"}
    </div>
  ),
}));

describe("DashboardLayout", () => {
  it("fetches the host's plan code and passes it down to DashboardHeader", async () => {
    getMeMock.mockResolvedValue({ subscription: { planCode: "PRO" } });

    render(
      <DashboardLayout>
        <div>content</div>
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(screen.getByTestId("dashboard-header")).toHaveTextContent("plan:PRO");
    });
  });

  it("falls back to no plan code when fetching the profile fails", async () => {
    getMeMock.mockRejectedValue(new Error("network error"));

    render(
      <DashboardLayout>
        <div>content</div>
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(screen.getByTestId("dashboard-header")).toBeInTheDocument();
    });
    expect(screen.getByTestId("dashboard-header")).toHaveTextContent("plan:none");
  });

  it("uses full-width layout on live room studio routes", async () => {
    for (const studioPath of ["/dashboard/rooms/rm_1", "/dashboard/rooms/rm_1/"]) {
      mockPathname = studioPath;
      getMeMock.mockResolvedValue({ subscription: { planCode: "PRO" } });

      const { unmount } = render(
        <DashboardLayout>
          <div>studio</div>
        </DashboardLayout>
      );

      await waitFor(() => {
        expect(screen.getByTestId("dashboard-header")).toHaveAttribute("data-full-width", "true");
      });
      const main = screen.getByRole("main");
      expect(main).toHaveClass("w-full");
      expect(main).not.toHaveClass("max-w-7xl");
      unmount();
    }
    mockPathname = "/dashboard";
  });

  it("uses standard max-w-7xl layout on room history and nested routes", async () => {
    for (const historyPath of [
      "/dashboard/rooms/rm_123/history",
      "/dashboard/rooms/rm_123/history/",
    ]) {
      mockPathname = historyPath;
      getMeMock.mockResolvedValue({ subscription: { planCode: "PRO" } });

      const { unmount } = render(
        <DashboardLayout>
          <div>history</div>
        </DashboardLayout>
      );

      await waitFor(() => {
        expect(screen.getByTestId("dashboard-header")).toHaveAttribute("data-full-width", "false");
      });
      const main = screen.getByRole("main");
      expect(main).toHaveClass("max-w-7xl");
      expect(main).not.toHaveClass("w-full");
      unmount();
    }
    mockPathname = "/dashboard";
  });

  it("passes isAdmin=true from getMe() when user is active ADMIN", async () => {
    getMeMock.mockResolvedValue({
      role: "ADMIN",
      status: "ACTIVE",
      subscription: { planCode: "ENTERPRISE" },
    });

    render(
      <DashboardLayout>
        <div>admin host</div>
      </DashboardLayout>
    );

    await waitFor(() => {
      expect(screen.getByTestId("dashboard-header")).toHaveAttribute("data-is-admin", "true");
    });
  });
});
