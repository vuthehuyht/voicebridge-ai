import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import {
  DEFAULT_FREE_ENTITLEMENTS,
  type PlanItem,
  type SubscriptionDetail,
  cancelMySubscription,
  cancelScheduledDowngrade,
  createSubscriptionCheckout,
  scheduleSubscriptionDowngrade,
} from "@/lib/plan-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { previewStripePromo } from "@/lib/wallet-api";
import { PlansTab } from "./plans-tab";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/wallet-api")>()),
  previewStripePromo: vi.fn(),
}));

vi.mock("@/lib/plan-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/plan-api")>()),
  cancelMySubscription: vi.fn(),
  cancelScheduledDowngrade: vi.fn(),
  createSubscriptionCheckout: vi.fn(),
  scheduleSubscriptionDowngrade: vi.fn(),
}));

vi.mock("@/lib/stripe-checkout", () => ({ redirectToStripeCheckout: vi.fn() }));

const PLANS: PlanItem[] = [
  { code: "FREE", name: "Free", priceUsd: "0.00", monthlyCredits: "0.00", sortOrder: 1 },
  { code: "PRO", name: "Pro", priceUsd: "19.00", monthlyCredits: "1800.00", sortOrder: 2 },
  { code: "BUSINESS", name: "Business", priceUsd: "59.00", monthlyCredits: "6000.00", sortOrder: 3 },
].map((plan) => ({ ...plan, topupBonusPct: 0, entitlements: DEFAULT_FREE_ENTITLEMENTS }));

const PRO_SUBSCRIPTION: SubscriptionDetail = {
  planCode: "PRO",
  planName: "Pro",
  status: "ACTIVE",
  paymentProvider: "STRIPE",
  currentPeriodStart: "2026-11-01T00:00:00Z",
  currentPeriodEnd: "2026-12-01T00:00:00Z",
  pastDueSince: null,
  cancelAtPeriodEnd: false,
  scheduledPlanCode: null,
  entitlements: DEFAULT_FREE_ENTITLEMENTS,
};

function makeFeedback() {
  const errorText = vi.fn<(message: string) => void>();
  const statusText = vi.fn<(message: string) => void>();
  // Components hand over locale-aware text; record what the default vi locale displays.
  return {
    showError: (message: LocalizedText) => errorText(message("vi")),
    showStatus: (message: LocalizedText) => statusText(message("vi")),
    clear: vi.fn(),
    clearError: vi.fn(),
    errorText,
    statusText,
  };
}

describe("PlansTab", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("cancels at period end, hands the update to the page and returns focus to the trigger", async () => {
    const updated = { ...PRO_SUBSCRIPTION, cancelAtPeriodEnd: true };
    vi.mocked(cancelMySubscription).mockResolvedValue(updated);
    const feedback = makeFeedback();
    const onSubscriptionChange = vi.fn();
    render(
      <PlansTab
        plans={PLANS}
        subscription={PRO_SUBSCRIPTION}
        onSubscriptionChange={onSubscriptionChange}
        feedback={feedback}
      />
    );

    const trigger = screen.getByRole("button", { name: "Hủy gia hạn cuối chu kỳ" });
    fireEvent.click(trigger);
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận hủy gia hạn" }));

    await waitFor(() => expect(onSubscriptionChange).toHaveBeenCalledWith(updated));
    expect(feedback.clear).toHaveBeenCalled();
    expect(feedback.statusText).toHaveBeenCalledWith(
      expect.stringContaining("Đã ghi nhận hủy gia hạn cuối chu kỳ")
    );
    expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    expect(trigger).toHaveFocus();
  });

  it("hides the cancel button for FREE or already-cancelled subscriptions", () => {
    const { rerender } = render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, cancelAtPeriodEnd: true, scheduledPlanCode: "FREE" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );
    expect(screen.getByTestId("cancel-scheduled-banner")).toHaveTextContent("sau ngày 01/12/2026");
    expect(screen.queryByRole("button", { name: "Hủy gia hạn cuối chu kỳ" })).toBeNull();

    rerender(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, planCode: "FREE", currentPeriodEnd: null }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );
    expect(screen.queryByRole("button", { name: "Hủy gia hạn cuối chu kỳ" })).toBeNull();
  });

  it("redirects to Stripe Checkout on upgrade and reports checkout errors", async () => {
    vi.mocked(createSubscriptionCheckout).mockResolvedValueOnce({
      checkoutUrl: "https://checkout.stripe.com/c/pay/cs_test",
    } as Awaited<ReturnType<typeof createSubscriptionCheckout>>);
    const feedback = makeFeedback();
    render(
      <PlansTab
        plans={PLANS}
        subscription={PRO_SUBSCRIPTION}
        onSubscriptionChange={vi.fn()}
        feedback={feedback}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Nâng lên Business" }));
    await waitFor(() =>
      expect(redirectToStripeCheckout).toHaveBeenCalledWith(
        "https://checkout.stripe.com/c/pay/cs_test"
      )
    );
    expect(screen.getByRole("button", { name: "Mặc định" })).toBeDisabled();

    vi.mocked(createSubscriptionCheckout).mockRejectedValueOnce(
      new ApiError(503, "SERVICE_UNAVAILABLE", "Stripe tạm thời không khả dụng.")
    );
    fireEvent.click(screen.getByRole("button", { name: "Nâng lên Business" }));
    await waitFor(() =>
      expect(feedback.errorText).toHaveBeenCalledWith(
        "Hệ thống tạm thời bận. Vui lòng thử lại sau ít phút."
      )
    );
  });

  it("schedules a downgrade instead of opening checkout and shows the scheduled plan", async () => {
    const business = { ...PRO_SUBSCRIPTION, planCode: "BUSINESS", planName: "Business" };
    const updated = { ...business, scheduledPlanCode: "PRO" };
    vi.mocked(scheduleSubscriptionDowngrade).mockResolvedValueOnce(updated);
    const feedback = makeFeedback();
    const onSubscriptionChange = vi.fn();
    const { rerender } = render(
      <PlansTab
        plans={PLANS}
        subscription={business}
        onSubscriptionChange={onSubscriptionChange}
        feedback={feedback}
      />
    );
    expect(screen.queryByTestId("downgrade-scheduled-banner")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "Hạ xuống Pro" }));

    await waitFor(() => expect(onSubscriptionChange).toHaveBeenCalledWith(updated));
    expect(scheduleSubscriptionDowngrade).toHaveBeenCalledWith("PRO");
    expect(createSubscriptionCheckout).not.toHaveBeenCalled();
    expect(redirectToStripeCheckout).not.toHaveBeenCalled();
    expect(feedback.statusText).toHaveBeenCalledWith(
      expect.stringContaining("Đã lên lịch hạ xuống gói Pro")
    );

    rerender(
      <PlansTab
        plans={PLANS}
        subscription={updated}
        onSubscriptionChange={onSubscriptionChange}
        feedback={feedback}
      />
    );
    expect(screen.getByTestId("downgrade-scheduled-banner")).toHaveTextContent(
      "Đã lên lịch hạ xuống gói Pro từ sau ngày 01/12/2026"
    );
    expect(screen.queryByTestId("cancel-scheduled-banner")).toBeNull();
    expect(screen.getByRole("button", { name: "Đã lên lịch" })).toBeDisabled();

    vi.mocked(cancelScheduledDowngrade).mockResolvedValueOnce(business);
    fireEvent.click(screen.getByRole("button", { name: "Giữ gói hiện tại" }));
    await waitFor(() => expect(onSubscriptionChange).toHaveBeenLastCalledWith(business));
    expect(feedback.statusText).toHaveBeenLastCalledWith(
      expect.stringContaining("Đã hủy lịch hạ gói")
    );
  });

  it("reports a failed downgrade request in Vietnamese", async () => {
    vi.mocked(scheduleSubscriptionDowngrade).mockRejectedValueOnce(
      new ApiError(400, "PLAN_DOWNGRADE_NOT_AVAILABLE", "Only an active subscription can schedule a downgrade")
    );
    const feedback = makeFeedback();
    const onSubscriptionChange = vi.fn();
    render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, planCode: "BUSINESS", planName: "Business" }}
        onSubscriptionChange={onSubscriptionChange}
        feedback={feedback}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Hạ xuống Pro" }));

    await waitFor(() =>
      expect(feedback.errorText).toHaveBeenCalledWith(
        "Không thể thay đổi lịch hạ gói với trạng thái gói hiện tại."
      )
    );
    expect(onSubscriptionChange).not.toHaveBeenCalled();
  });

  it("sends a PAST_DUE downgrade to checkout and locks it for non-Stripe plans", async () => {
    vi.mocked(createSubscriptionCheckout).mockResolvedValueOnce({
      checkoutUrl: "https://checkout.stripe.com/c/pay/cs_down",
    } as Awaited<ReturnType<typeof createSubscriptionCheckout>>);
    const business = { ...PRO_SUBSCRIPTION, planCode: "BUSINESS", planName: "Business" };
    const { rerender } = render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...business, status: "PAST_DUE" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Hạ xuống Pro" }));
    await waitFor(() => expect(createSubscriptionCheckout).toHaveBeenCalledWith("PRO"));
    expect(scheduleSubscriptionDowngrade).not.toHaveBeenCalled();

    rerender(
      <PlansTab
        plans={PLANS}
        subscription={{ ...business, paymentProvider: "VIETQR" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );
    expect(screen.getByRole("button", { name: "Chưa hỗ trợ hạ gói" })).toBeDisabled();
  });

  it("opens VietQrPaymentModal when VietQR payment method is selected", async () => {
    vi.mocked(createSubscriptionCheckout).mockResolvedValueOnce({
      sessionId: null,
      checkoutUrl: null,
      transactionId: "TR888999",
      provider: "VIETQR",
      amountUsd: "19.00",
      creditsGranted: "2000.00",
      bonusCredits: "0.00",
      txCode: "TR888999",
      qrCodeDataUrl: "data:image/png;base64,abc",
      amountVnd: 484500,
      exchangeRate: 25500,
      bankName: "TPBank",
      bankBin: "970423",
      accountNumber: "0000000001",
      accountName: "Tai khoan test",
      expiresAt: new Date(Date.now() + 600_000).toISOString(),
    });

    render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, planCode: "FREE", planName: "Free" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Chuyển khoản VietQR" }));
    fireEvent.click(screen.getByRole("button", { name: "Nâng lên Pro" }));

    await waitFor(() =>
      expect(createSubscriptionCheckout).toHaveBeenCalledWith("PRO", { provider: "VIETQR" })
    );
    expect(await screen.findByText("TR888999")).toBeInTheDocument();
  });

  it("renders Renew with VietQR button on active VIETQR subscription and triggers checkout", async () => {
    vi.mocked(createSubscriptionCheckout).mockResolvedValueOnce({
      sessionId: null,
      checkoutUrl: null,
      transactionId: "TR999000",
      provider: "VIETQR",
      amountUsd: "19.00",
      creditsGranted: "2000.00",
      bonusCredits: "0.00",
      txCode: "TR999000",
      qrCodeDataUrl: "data:image/png;base64,abc",
      amountVnd: 484500,
      exchangeRate: 25500,
      bankName: "TPBank",
      bankBin: "970423",
      accountNumber: "0000000001",
      accountName: "Tai khoan test",
      expiresAt: new Date(Date.now() + 600_000).toISOString(),
    });

    render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, paymentProvider: "VIETQR" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Gia hạn bằng VietQR" }));

    await waitFor(() =>
      expect(createSubscriptionCheckout).toHaveBeenCalledWith("PRO", { provider: "VIETQR" })
    );
    expect(await screen.findByText("TR999000")).toBeInTheDocument();
  });

  it("applies a Stripe discount code before checkout and hides it for VietQR", async () => {
    vi.mocked(previewStripePromo).mockResolvedValueOnce({
      code: "SAVE20",
      itemType: "SUBSCRIPTION",
      discountType: "PERCENT",
      discountValue: "20.00",
      duration: "once",
      durationInMonths: null,
      items: [
        {
          itemCode: "PRO",
          originalAmountUsd: "19.00",
          discountAmountUsd: "3.80",
          finalAmountUsd: "15.20",
          eligible: true,
          reasonCode: null,
        },
        {
          itemCode: "BUSINESS",
          originalAmountUsd: "59.00",
          discountAmountUsd: "0.00",
          finalAmountUsd: "59.00",
          eligible: false,
          reasonCode: "PROMO_CODE_MIN_AMOUNT_NOT_MET",
        },
      ],
    });
    vi.mocked(createSubscriptionCheckout).mockResolvedValueOnce({
      sessionId: "cs_disc_1",
      checkoutUrl: "https://checkout.stripe.com/c/pay/cs_disc_1",
      transactionId: "sub_disc_1",
      provider: "STRIPE",
      amountUsd: "15.20",
      creditsGranted: "1800.00",
      bonusCredits: "0.00",
    });

    render(
      <PlansTab
        plans={PLANS}
        subscription={{ ...PRO_SUBSCRIPTION, planCode: "FREE", planName: "Free", paymentProvider: "FREE" }}
        onSubscriptionChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    const promoInput = screen.getByPlaceholderText(/SAVE20/i);
    fireEvent.change(promoInput, { target: { value: "save20" } });
    fireEvent.click(screen.getByRole("button", { name: "Áp mã giảm" }));

    expect(await screen.findByText(/SAVE20/)).toBeInTheDocument();
    // Each card shows its own server-priced result.
    expect(screen.getByText("$15.20")).toBeInTheDocument();
    expect(screen.getByText(/Mã không áp dụng cho gói này/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Nâng lên Pro/i }));
    await waitFor(() =>
      expect(createSubscriptionCheckout).toHaveBeenCalledWith("PRO", { promoCode: "SAVE20" })
    );

    // Switching to VietQR hides the Stripe discount section
    fireEvent.click(screen.getByRole("button", { name: /Chuyển khoản VietQR/i }));
    expect(screen.queryByPlaceholderText(/SAVE20/i)).not.toBeInTheDocument();
  });
});
