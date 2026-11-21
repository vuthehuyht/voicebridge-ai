import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import BillingPage from "./page";
import { saveAuthSession } from "@/lib/auth-storage";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

const PRO_ENTITLEMENTS = {
  ...DEFAULT_FREE_ENTITLEMENTS,
  allowedRoomModes: ["1_ON_1", "BROADCAST"] as ("1_ON_1" | "BROADCAST")[],
  maxTargetLangs: 3,
  maxListeners: 100,
  maxRoomDurationMinutes: null,
  allowTts: true,
  transcriptRetentionDays: 30,
  exportFormats: ["txt", "md"],
  aiSummaryLevel: "SOURCE_ONLY" as const,
};

interface MockBillingOptions {
  planCode?: "FREE" | "PRO" | "BUSINESS";
  status?: string;
  cancelAtPeriodEnd?: boolean;
  pastDueSince?: string | null;
  currentPeriodEnd?: string | null;
  cancelFails?: boolean;
  loadFails?: boolean;
}

function mockBillingFetches(options?: MockBillingOptions) {
  const planCode = options?.planCode ?? "PRO";
  const planName = planCode === "FREE" ? "Free" : planCode === "BUSINESS" ? "Business" : "Pro";
  const status = options?.status ?? "ACTIVE";
  const cancelAtPeriodEnd = options?.cancelAtPeriodEnd ?? false;
  const pastDueSince =
    options && "pastDueSince" in options
      ? options.pastDueSince
      : status === "PAST_DUE"
        ? "2026-11-20T00:00:00Z"
        : null;
  const currentPeriodEnd =
    options && "currentPeriodEnd" in options
      ? options.currentPeriodEnd
      : planCode === "FREE"
        ? null
        : "2026-12-01T00:00:00Z";

  return vi.spyOn(globalThis, "fetch").mockImplementation((input, init) => {
    const url = String(input);
    if (options?.loadFails) {
      return Promise.reject(new Error("Network offline"));
    }
    if (url.endsWith("/api/v1/plans")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            plans: [
              {
                code: "FREE",
                name: "Free",
                priceUsd: "0.00",
                monthlyCredits: "0.00",
                topupBonusPct: 0,
                entitlements: DEFAULT_FREE_ENTITLEMENTS,
                sortOrder: 1,
              },
              {
                code: "PRO",
                name: "Pro",
                priceUsd: "19.00",
                monthlyCredits: "1800.00",
                topupBonusPct: 5,
                entitlements: PRO_ENTITLEMENTS,
                sortOrder: 2,
              },
              {
                code: "BUSINESS",
                name: "Business",
                priceUsd: "59.00",
                monthlyCredits: "6000.00",
                topupBonusPct: 10,
                entitlements: {
                  ...PRO_ENTITLEMENTS,
                  maxTargetLangs: 6,
                  allowAutoTopup: true,
                  allowVatInvoice: true,
                },
                sortOrder: 3,
              },
              {
                code: "ENTERPRISE",
                name: "Enterprise",
                priceUsd: "199.00",
                monthlyCredits: "21000.00",
                topupBonusPct: 15,
                entitlements: {
                  ...PRO_ENTITLEMENTS,
                  maxTargetLangs: 10,
                  allowAutoTopup: true,
                  allowVatInvoice: true,
                },
                sortOrder: 4,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/subscriptions/me")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            planCode,
            planName,
            status,
            paymentProvider: planCode === "FREE" ? "SYSTEM" : "STRIPE",
            currentPeriodStart: planCode === "FREE" ? null : "2026-11-01T00:00:00Z",
            currentPeriodEnd,
            pastDueSince,
            cancelAtPeriodEnd,
            scheduledPlanCode: cancelAtPeriodEnd ? "FREE" : null,
            entitlements: planCode === "FREE" ? DEFAULT_FREE_ENTITLEMENTS : PRO_ENTITLEMENTS,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/subscriptions/cancel") && init?.method === "POST") {
      if (options?.cancelFails) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              error: {
                code: "BAD_REQUEST",
                message: "Subscription cannot be cancelled right now.",
              },
            }),
            { status: 400, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return Promise.resolve(
        new Response(
          JSON.stringify({
            planCode,
            planName,
            status: "ACTIVE",
            paymentProvider: "STRIPE",
            currentPeriodStart: "2026-11-01T00:00:00Z",
            currentPeriodEnd: "2026-12-01T00:00:00Z",
            pastDueSince: null,
            cancelAtPeriodEnd: true,
            scheduledPlanCode: "FREE",
            entitlements: PRO_ENTITLEMENTS,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/credit-packs")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            planCode,
            topupBonusPct: 5,
            packs: [
              {
                code: "PACK_S",
                name: "Starter Pack",
                priceUsd: "10.00",
                baseCredits: "1000.00",
                bonusPct: 5,
                bonusCredits: "50.00",
                totalCredits: "1050.00",
                sortOrder: 1,
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/users/me")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            id: "user-1",
            email: "host@example.com",
            role: "HOST",
            status: "ACTIVE",
            fullName: "Pro Host",
            phoneNumber: null,
            bio: null,
            avatarUrl: null,
            timezone: "Asia/Ho_Chi_Minh",
            defaultSourceLang: "vi-VN",
            defaultTargetLangs: ["en-US"],
            companyName: null,
            taxCode: null,
            companyAddress: null,
            preferences: {},
            wallet: {
              balance: "2050.00",
              totalCredits: "2050.00",
              promoCredits: "50.00",
              promoExpiresAt: "2026-12-10T00:00:00Z",
              planCredits: "1800.00",
              planCreditsExpiresAt: "2026-12-01T00:00:00Z",
              topupCredits: "200.00",
              autoDegradeTts: true,
              autoTopupEnabled: false,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    return Promise.reject(new Error(`Unexpected fetch URL: ${url}`));
  });
}

describe("Billing Page (/dashboard/billing)", () => {
  beforeEach(() => {
    window.localStorage.clear();
    saveAuthSession(
      {
        tokens: {
          accessToken: "billing-token",
          idToken: "billing-id",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Pro Host",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("loads plans, allows cancelling paid subscription at period end, and displays 3-bucket packs tab", async () => {
    const fetchSpy = mockBillingFetches();
    render(<BillingPage />);

    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");

    // Open cancel modal and confirm cancellation
    fireEvent.click(screen.getByRole("button", { name: /hủy gia hạn cuối chu kỳ/i }));
    fireEvent.click(screen.getByRole("button", { name: /xác nhận hủy gia hạn/i }));

    expect(await screen.findByTestId("cancel-scheduled-banner")).toHaveTextContent(
      /đã lên lịch hủy gia hạn/i
    );
    expect(
      fetchSpy.mock.calls.some(
        ([url, init]) =>
          String(url).endsWith("/api/v1/subscriptions/cancel") && init?.method === "POST"
      )
    ).toBe(true);

    // Switch to Top-up Packs tab and inspect 3 buckets + +5% bonus
    fireEvent.click(screen.getByRole("tab", { name: /mua thêm credit/i }));
    expect(screen.getByText("2.050 Cr")).toBeInTheDocument();
    expect(screen.getByText("1.050 Cr")).toBeInTheDocument();
    expect(screen.getByText(/\+ 50 Cr bonus \(\+5%\)/i)).toBeInTheDocument();
  });

  it("shows cancel API error inside the confirmation modal and closes modal on Escape", async () => {
    mockBillingFetches({ cancelFails: true });
    render(<BillingPage />);

    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");
    fireEvent.click(screen.getByRole("button", { name: /hủy gia hạn cuối chu kỳ/i }));

    const dialog = screen.getByRole("dialog", { name: /xác nhận hủy gia hạn/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /xác nhận hủy gia hạn/i }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      /Subscription cannot be cancelled right now/i
    );

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows Retry button on load failure, hides fake 0 Cr wallet on Packs tab, and recovers on Retry", async () => {
    const spy = mockBillingFetches({ loadFails: true });
    render(<BillingPage />);

    expect(await screen.findByRole("alert")).toHaveTextContent(/không thể tải đầy đủ/i);
    fireEvent.click(screen.getByRole("tab", { name: /mua thêm credit/i }));
    expect(screen.queryByText("0 Cr")).toBeNull();
    expect(screen.getByText(/không thể hiển thị số dư ví credit 3 ngăn/i)).toBeInTheDocument();

    spy.mockRestore();
    mockBillingFetches();
    fireEvent.click(screen.getByRole("button", { name: /thử lại/i }));
    expect(await screen.findByText("2.050 Cr")).toBeInTheDocument();
  });

  it("shows PAST_DUE Grace Period banner with amber status badge and safe null-date wording", async () => {
    mockBillingFetches({ status: "PAST_DUE", pastDueSince: null });
    render(<BillingPage />);

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent(/3 ngày ân hạn/i);
    });
    expect(screen.getByRole("alert")).toHaveTextContent(/kể từ khi gia hạn thất bại/i);
    expect(screen.getByRole("alert")).not.toHaveTextContent(/không giới hạn/i);
    expect(screen.getByTestId("subscription-status-badge").className).toContain("amber");
  });

  it("differentiates downgrade vs upgrade CTAs for BUSINESS plan and hides cancel button for FREE / already-cancelled", async () => {
    const spy = mockBillingFetches({ planCode: "BUSINESS", cancelAtPeriodEnd: true });
    const { unmount } = render(<BillingPage />);

    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent(
      "Business (BUSINESS)"
    );
    expect(screen.getByRole("button", { name: /hạ xuống pro/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /nâng lên enterprise/i })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /hủy gia hạn cuối chu kỳ/i })).toBeNull();
    expect(screen.getByTestId("cancel-scheduled-banner")).toBeInTheDocument();

    unmount();
    spy.mockRestore();

    mockBillingFetches({ planCode: "FREE" });
    render(<BillingPage />);
    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Free (FREE)");
    expect(screen.queryByRole("button", { name: /hủy gia hạn cuối chu kỳ/i })).toBeNull();
  });
});
