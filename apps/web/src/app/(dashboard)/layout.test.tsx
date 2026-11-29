import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import DashboardLayout from "./layout";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ replace: vi.fn(), push: vi.fn() }),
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
  DashboardHeader: ({ planCode }: { planCode?: string | null }) => (
    <div data-testid="dashboard-header">plan:{planCode ?? "none"}</div>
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
});
