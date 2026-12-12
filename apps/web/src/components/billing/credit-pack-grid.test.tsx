import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import type { CreditPackListResponse } from "@/lib/plan-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { createWalletTopupCheckout } from "@/lib/wallet-api";
import { CreditPackGrid } from "./credit-pack-grid";

vi.mock("@/lib/wallet-api", () => ({ createWalletTopupCheckout: vi.fn() }));
vi.mock("@/lib/stripe-checkout", () => ({ redirectToStripeCheckout: vi.fn() }));

const PACKS: CreditPackListResponse = {
  planCode: "PRO",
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
};

function makeFeedback() {
  return { showError: vi.fn(), showStatus: vi.fn(), clear: vi.fn(), clearError: vi.fn() };
}

describe("CreditPackGrid", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows the plan bonus and redirects to Stripe Checkout for the chosen pack", async () => {
    vi.mocked(createWalletTopupCheckout).mockResolvedValue({
      checkoutUrl: "https://checkout.stripe.com/c/pay/cs_pack",
      creditsGranted: "1050.00",
    } as Awaited<ReturnType<typeof createWalletTopupCheckout>>);
    const feedback = makeFeedback();
    render(<CreditPackGrid creditPacks={PACKS} feedback={feedback} />);

    expect(screen.getByText(/bonus \(\+5%\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Mua Starter Pack" }));

    await waitFor(() =>
      expect(redirectToStripeCheckout).toHaveBeenCalledWith(
        "https://checkout.stripe.com/c/pay/cs_pack"
      )
    );
    expect(createWalletTopupCheckout).toHaveBeenCalledWith("PACK_S");
    expect(feedback.showStatus).toHaveBeenCalledWith(expect.stringContaining("Starter Pack"));
  });

  it("reports the API error and does not redirect", async () => {
    vi.mocked(createWalletTopupCheckout).mockRejectedValue(
      new ApiError(400, "BAD_REQUEST", "Gói không hợp lệ.")
    );
    const feedback = makeFeedback();
    render(<CreditPackGrid creditPacks={PACKS} feedback={feedback} />);

    fireEvent.click(screen.getByRole("button", { name: "Mua Starter Pack" }));

    await waitFor(() =>
      expect(feedback.showError).toHaveBeenCalledWith(
        "Yêu cầu không hợp lệ. Vui lòng kiểm tra lại thông tin."
      )
    );
    expect(redirectToStripeCheckout).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Mua Starter Pack" })).toBeEnabled();
  });

  it("opens VietQrPaymentModal when VietQR payment method is selected", async () => {
    vi.mocked(createWalletTopupCheckout).mockResolvedValueOnce({
      sessionId: null,
      checkoutUrl: null,
      transactionId: "TR777888",
      provider: "VIETQR",
      amountUsd: "10.00",
      creditsGranted: "1000.00",
      bonusCredits: "0.00",
      txCode: "TR777888",
      qrCodeDataUrl: "data:image/png;base64,abc",
      amountVnd: 255000,
      exchangeRate: 25500,
      bankName: "TPBank",
      bankBin: "970423",
      accountNumber: "0000000001",
      accountName: "Tai khoan test",
      expiresAt: new Date(Date.now() + 600_000).toISOString(),
    });
    const feedback = makeFeedback();
    render(<CreditPackGrid creditPacks={PACKS} feedback={feedback} />);

    fireEvent.click(screen.getByRole("button", { name: "Chuyển khoản VietQR" }));
    fireEvent.click(screen.getByRole("button", { name: "Mua Starter Pack" }));

    await waitFor(() =>
      expect(createWalletTopupCheckout).toHaveBeenCalledWith("PACK_S", { provider: "VIETQR" })
    );
    expect(redirectToStripeCheckout).not.toHaveBeenCalled();
    expect(await screen.findByText("TR777888")).toBeInTheDocument();
  });
});
