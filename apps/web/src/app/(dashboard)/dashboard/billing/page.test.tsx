import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import BillingPage from "./page";
import { saveAuthSession } from "@/lib/auth-storage";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn(), replace: vi.fn() }),
}));

vi.mock("@/components/billing/stripe-card-modal", () => ({
  StripeCardModal: ({
    isOpen,
    clientSecret,
    onClose,
    onConfirmed,
  }: {
    isOpen: boolean;
    clientSecret: string | null;
    onClose: () => void;
    onConfirmed: (pmId: string) => Promise<void> | void;
  }) =>
    isOpen ? (
      <div role="dialog" aria-label="Stripe Card Modal" data-client-secret={clientSecret}>
        <button type="button" onClick={() => void onConfirmed("pm_live_visa_4242")}>
          Xác nhận thẻ Stripe Test
        </button>
        <button type="button" onClick={onClose}>
          Đóng modal thẻ
        </button>
      </div>
    ) : null,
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
  cancelCheckoutFails?: boolean;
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
    if (url.includes("/cancel-checkout")) {
      if (options?.cancelCheckoutFails) {
        return Promise.reject(new Error("Network offline"));
      }
      return Promise.resolve(
        new Response(JSON.stringify({ transactionId: "T1", status: "CANCELLED" }), {
          status: 200,
          headers: { "Content-Type": "application/json" },
        })
      );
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
            entitlements:
              planCode === "FREE"
                ? DEFAULT_FREE_ENTITLEMENTS
                : planCode === "BUSINESS"
                  ? { ...PRO_ENTITLEMENTS, allowAutoTopup: true, allowVatInvoice: true }
                  : PRO_ENTITLEMENTS,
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
    if (url.endsWith("/api/v1/wallets/me")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            promoCredits: "50.00",
            promoExpiresAt: "2026-12-10T00:00:00Z",
            planCredits: "1800.00",
            planCreditsExpiresAt: "2026-12-01T00:00:00Z",
            topupCredits: "200.00",
            totalCredits: "2050.00",
            autoDegradeTts: true,
            autoTopupEnabled: false,
            autoTopupThresholdCredits: null,
            autoTopupPackCode: null,
            defaultPaymentMethodId: null,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/wallets/promo-redeem") && init?.method === "POST") {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            code: "LAUNCH500",
            creditsGranted: "500.00",
            promoExpiresAt: "2026-12-20T00:00:00Z",
            wallet: {
              promoCredits: "550.00",
              promoExpiresAt: "2026-12-20T00:00:00Z",
              planCredits: "1800.00",
              planCreditsExpiresAt: "2026-12-01T00:00:00Z",
              topupCredits: "200.00",
              totalCredits: "2550.00",
              autoDegradeTts: true,
              autoTopupEnabled: false,
              autoTopupThresholdCredits: null,
              autoTopupPackCode: null,
              defaultPaymentMethodId: null,
            },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.includes("/api/v1/wallets/me/topup-history")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "tx-uuid-1",
                transactionId: "topup_chk_001",
                type: "TOP_UP",
                provider: "STRIPE",
                status: "SUCCEEDED",
                amountUsd: "10.00",
                creditsGranted: "1050.00",
                bonusCredits: "50.00",
                bucket: "TOPUP",
                planCode: null,
                packCode: "PACK_S",
                receiptUrl: "/api/v1/wallets/transactions/tx-uuid-1/receipt",
                createdAt: "2026-11-20T10:00:00Z",
                completedAt: "2026-11-20T10:01:00Z",
              },
            ],
            total: 1,
            page: 1,
            limit: 25,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.includes("/api/v1/wallets/me/usage-history")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            items: [
              {
                id: "led-1",
                eventType: "GRANT_PLAN",
                referenceId: "sub_001",
                description: "Monthly plan credits (PRO)",
                creditsDelta: "1800.00",
                bucketBreakdown: { promo: "0.00", plan: "1800.00", topup: "0.00" },
                balanceAfter: "2050.00",
                createdAt: "2026-11-01T00:00:00Z",
              },
              {
                id: "led-2",
                eventType: "ROOM_USAGE",
                referenceId: "room-bd-1",
                description: "Session Q4 Townhall",
                creditsDelta: "-2.60",
                bucketBreakdown: { promo: "2.60", plan: "0.00", topup: "0.00" },
                balanceAfter: "2047.40",
                createdAt: "2026-11-02T00:00:00Z",
              },
            ],
            total: 2,
            page: 1,
            limit: 25,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/wallets/me/sessions/room-bd-1/breakdown")) {
      return Promise.resolve(
        new Response(
          JSON.stringify({
            roomId: "room-bd-1",
            roomTitle: "Q4 Townhall",
            totalAudioSeconds: "15.00",
            totalListenerSeconds: 150,
            totalTranslatedChars: 200,
            totalTtsChars: 100,
            sttCredits: "1.38",
            mtCredits: "0.70",
            ttsCredits: "0.40",
            listenerCredits: "0.12",
            totalCredits: "2.60",
            bucketBreakdown: { promo: "2.60", plan: "0.00", topup: "0.00" },
            intervals: [
              {
                intervalIndex: 1,
                startTime: "2026-11-02T00:00:00Z",
                endTime: "2026-11-02T00:00:15Z",
                durationSeconds: "15.00",
                audioSeconds: "15.00",
                listenerSeconds: 150,
                mtCharacterCount: 200,
                ttsCharacterCount: 100,
                creditsDeducted: "2.60",
                deductedBreakdown: { promo: "2.60", plan: "0.00", topup: "0.00" },
              },
            ],
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );
    }
    if (url.endsWith("/api/v1/wallets/me/sessions/room-bd-1/breakdown?format=csv")) {
      return Promise.resolve(
        new Response("interval_index,credits_deducted\n1,2.60\n", {
          status: 200,
          headers: { "Content-Type": "text/csv; charset=utf-8" },
        })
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
    resetLocaleStoreForTests();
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

  describe("Stripe cancel return", () => {
    afterEach(() => {
      window.history.replaceState(null, "", "/");
    });

    const cancelCalls = (fetchSpy: ReturnType<typeof mockBillingFetches>) =>
      fetchSpy.mock.calls
        .filter(([url]) => String(url).includes("/cancel-checkout"))
        .map(([url, init]) => [String(url).replace(/^.*\/api\/v1/, ""), init?.method]);

    it("releases the cancelled checkout named by tx and still shows the cancel notice", async () => {
      window.history.replaceState(null, "", "/dashboard/billing?checkout=cancel&type=plan&tx=T1");
      const fetchSpy = mockBillingFetches();
      render(<BillingPage />);

      expect(await screen.findByText(/đã hủy phiên thanh toán stripe/i)).toBeInTheDocument();
      await waitFor(() =>
        expect(cancelCalls(fetchSpy)).toEqual([
          ["/wallets/transactions/T1/cancel-checkout", "POST"],
        ])
      );
    });

    it("re-translates the Stripe return notice when the locale changes", async () => {
      setCurrentLocale("en");
      window.history.replaceState(null, "", "/dashboard/billing?checkout=success&type=plan");
      mockBillingFetches();
      render(
        <I18nProvider>
          <BillingPage />
        </I18nProvider>
      );

      expect(await screen.findByRole("status")).toHaveTextContent(/^Stripe payment recorded\./);
      act(() => setCurrentLocale("vi"));
      expect(screen.getByRole("status")).toHaveTextContent(/^Thanh toán Stripe đã được ghi nhận\./);
    });

    it("releases a quick top-up checkout cancelled from the room modal", async () => {
      window.history.replaceState(null, "", "/dashboard/billing?topup=cancel&tx=T2");
      const fetchSpy = mockBillingFetches();
      render(<BillingPage />);

      expect(await screen.findByTestId("current-plan-code")).toBeInTheDocument();
      await waitFor(() =>
        expect(cancelCalls(fetchSpy)).toEqual([
          ["/wallets/transactions/T2/cancel-checkout", "POST"],
        ])
      );
    });

    it("does not cancel anything on a success return", async () => {
      window.history.replaceState(null, "", "/dashboard/billing?checkout=success&tx=T1");
      const fetchSpy = mockBillingFetches();
      render(<BillingPage />);

      expect(await screen.findByTestId("current-plan-code")).toBeInTheDocument();
      expect(cancelCalls(fetchSpy)).toEqual([]);
    });

    it("ignores a failed release call without showing an error", async () => {
      window.history.replaceState(null, "", "/dashboard/billing?checkout=cancel&tx=T1");
      const fetchSpy = mockBillingFetches({ cancelCheckoutFails: true });
      render(<BillingPage />);

      expect(await screen.findByTestId("current-plan-code")).toBeInTheDocument();
      await waitFor(() => expect(cancelCalls(fetchSpy)).toHaveLength(1));
      expect(screen.queryByText(/network offline/i)).not.toBeInTheDocument();
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });
  });

  it("silently refreshes the wallet when the Host returns to the page (late VietQR confirm)", async () => {
    const fetchSpy = mockBillingFetches();
    render(<BillingPage />);
    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");
    const walletCalls = () =>
      fetchSpy.mock.calls.filter(([url]) => String(url).endsWith("/api/v1/wallets/me")).length;
    const initialCalls = walletCalls();

    fireEvent(window, new Event("focus"));
    await waitFor(() => expect(walletCalls()).toBe(initialCalls + 1));
    // No full-page spinner: the tabs stay mounted during a background refresh.
    expect(screen.getByTestId("current-plan-code")).toBeInTheDocument();

    // Throttled: a second return right away does not refetch.
    fireEvent(window, new Event("focus"));
    expect(walletCalls()).toBe(initialCalls + 1);
  });

  it("shows cancel API error inside the confirmation modal and closes modal on Escape", async () => {
    mockBillingFetches({ cancelFails: true });
    render(<BillingPage />);

    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");
    fireEvent.click(screen.getByRole("button", { name: /hủy gia hạn cuối chu kỳ/i }));

    const dialog = screen.getByRole("dialog", { name: /xác nhận hủy gia hạn/i });
    fireEvent.click(within(dialog).getByRole("button", { name: /xác nhận hủy gia hạn/i }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      /Yêu cầu không hợp lệ/i
    );

    await waitFor(() => {
      fireEvent.keyDown(window, { key: "Escape" });
      expect(screen.queryByRole("dialog")).toBeNull();
    });
  });

  it("re-translates action status and load error banners when the locale changes", async () => {
    setCurrentLocale("en");
    const spy = mockBillingFetches({ loadFails: true });
    const { unmount } = render(
      <I18nProvider>
        <BillingPage />
      </I18nProvider>
    );
    expect(await screen.findByRole("alert")).toHaveTextContent(/^Unable to load all plan/);
    act(() => setCurrentLocale("vi"));
    expect(screen.getByRole("alert")).toHaveTextContent(/^Không thể tải đầy đủ thông tin gói/);
    unmount();

    spy.mockRestore();
    act(() => setCurrentLocale("en"));
    mockBillingFetches();
    render(
      <I18nProvider>
        <BillingPage />
      </I18nProvider>
    );
    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");
    fireEvent.click(screen.getByRole("button", { name: "Cancel at period end" }));
    fireEvent.click(screen.getByRole("button", { name: "Confirm cancellation" }));
    expect(await screen.findByRole("status")).toHaveTextContent(
      /^End-of-period cancellation recorded\./
    );
    act(() => setCurrentLocale("vi"));
    expect(screen.getByRole("status")).toHaveTextContent(/^Đã ghi nhận hủy gia hạn cuối chu kỳ\./);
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

  it("redeems promo code and renders Top-up History & Usage History tabs", async () => {
    mockBillingFetches();
    render(<BillingPage />);

    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent("Pro (PRO)");

    // Switch to Packs tab and redeem a promo code
    fireEvent.click(screen.getByRole("tab", { name: /mua thêm credit/i }));
    fireEvent.change(screen.getByLabelText(/mã khuyến mãi/i), {
      target: { value: "LAUNCH500" },
    });
    fireEvent.click(screen.getByRole("button", { name: /áp dụng/i }));
    expect(await screen.findByRole("status")).toHaveTextContent(/LAUNCH500/i);
    expect(screen.getByText("2.550 Cr")).toBeInTheDocument();

    // Switch to Top-up History tab
    fireEvent.click(screen.getByRole("tab", { name: /lịch sử nạp tiền/i }));
    expect(await screen.findByText("PACK_S")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /pdf/i })).toBeInTheDocument();

    // Switch to Usage History tab and open Session Breakdown modal (intervals + CSV button)
    fireEvent.click(screen.getByRole("tab", { name: /lịch sử sử dụng/i }));
    expect(await screen.findByText("Monthly plan credits (PRO)")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /đối soát/i }));
    const modal = await screen.findByRole("dialog", { name: /bảng kê đối soát phiên dịch/i });
    expect(within(modal).getByText(/Q4 Townhall/i)).toBeInTheDocument();
    expect(within(modal).getByText("200 / 100")).toBeInTheDocument();
    expect(within(modal).getByRole("button", { name: /xuất csv/i })).toBeInTheDocument();
  });

  it("opens Stripe Elements modal for live SetupIntent and confirms saved card for BUSINESS host", async () => {
    const baseSpy = mockBillingFetches({ planCode: "BUSINESS" });
    const baseImpl = baseSpy.getMockImplementation();
    baseSpy.mockImplementation((input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/wallets/me/payment-methods/setup-intent")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              setupIntentId: "seti_live_123",
              clientSecret: "seti_live_123_secret_xyz",
              customerId: "cus_live_123",
            }),
            { status: 201, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      if (url.endsWith("/api/v1/wallets/me/payment-methods/confirm")) {
        return Promise.resolve(
          new Response(
            JSON.stringify({
              id: "pm_live_visa_4242",
              brand: "visa",
              last4: "4242",
              expMonth: 12,
              expYear: 2030,
              isDefault: true,
            }),
            { status: 200, headers: { "Content-Type": "application/json" } }
          )
        );
      }
      return baseImpl ? baseImpl(input, init) : Promise.reject(new Error(`Unexpected ${url}`));
    });

    render(<BillingPage />);
    expect(await screen.findByTestId("current-plan-code")).toHaveTextContent(
      "Business (BUSINESS)"
    );

    fireEvent.click(screen.getByRole("tab", { name: /mua thêm credit/i }));
    const addCardButton = await screen.findByRole("button", { name: /liên kết thẻ stripe/i });
    fireEvent.click(addCardButton);

    const cardDialog = await screen.findByRole("dialog", { name: "Stripe Card Modal" });
    expect(cardDialog).toHaveAttribute("data-client-secret", "seti_live_123_secret_xyz");

    fireEvent.click(within(cardDialog).getByRole("button", { name: "Xác nhận thẻ Stripe Test" }));

    expect(await screen.findByRole("status")).toHaveTextContent(/VISA •••• 4242/i);
  });

  it("renders English billing header and tabs when locale is set to en", async () => {
    setCurrentLocale("en");
    mockBillingFetches({ planCode: "PRO" });

    render(
      <I18nProvider>
        <BillingPage />
      </I18nProvider>
    );

    expect(
      await screen.findByRole("heading", { name: "Plans & Credit Wallet" })
    ).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: "Buy Credits" })).toBeInTheDocument();
  });
});
