import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import {
  DEFAULT_FREE_ENTITLEMENTS,
  type PlanItem,
  type SubscriptionDetail,
  cancelMySubscription,
  createSubscriptionCheckout,
} from "@/lib/plan-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { PlansTab } from "./plans-tab";

vi.mock("@/lib/plan-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/plan-api")>()),
  cancelMySubscription: vi.fn(),
  createSubscriptionCheckout: vi.fn(),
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
  return { showError: vi.fn(), showStatus: vi.fn(), clear: vi.fn(), clearError: vi.fn() };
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
    expect(feedback.showStatus).toHaveBeenCalledWith(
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
      new ApiError(503, "STRIPE_UNAVAILABLE", "Stripe tạm thời không khả dụng.")
    );
    fireEvent.click(screen.getByRole("button", { name: "Nâng lên Business" }));
    await waitFor(() =>
      expect(feedback.showError).toHaveBeenCalledWith("Stripe tạm thời không khả dụng.")
    );
  });
});
