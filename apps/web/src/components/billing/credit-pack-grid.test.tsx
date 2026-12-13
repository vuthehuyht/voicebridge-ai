import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import type { CreditPackListResponse } from "@/lib/plan-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { createWalletTopupCheckout, previewStripePromo } from "@/lib/wallet-api";
import { CreditPackGrid } from "./credit-pack-grid";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/wallet-api")>()),
  createWalletTopupCheckout: vi.fn(),
  previewStripePromo: vi.fn(),
}));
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
    expect(feedback.statusText).toHaveBeenCalledWith(expect.stringContaining("Starter Pack"));
  });

  it("reports the API error and does not redirect", async () => {
    vi.mocked(createWalletTopupCheckout).mockRejectedValue(
      new ApiError(400, "BAD_REQUEST", "Gói không hợp lệ.")
    );
    const feedback = makeFeedback();
    render(<CreditPackGrid creditPacks={PACKS} feedback={feedback} />);

    fireEvent.click(screen.getByRole("button", { name: "Mua Starter Pack" }));

    await waitFor(() =>
      expect(feedback.errorText).toHaveBeenCalledWith(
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

  it("shows each pack's own promo price and only sends the code for eligible packs", async () => {
    const packs: CreditPackListResponse = {
      ...PACKS,
      packs: [
        ...PACKS.packs,
        {
          code: "PACK_L",
          name: "Large Pack",
          priceUsd: "50.00",
          baseCredits: "6000.00",
          bonusPct: 5,
          bonusCredits: "300.00",
          totalCredits: "6300.00",
          sortOrder: 2,
        },
      ],
    };
    vi.mocked(previewStripePromo).mockResolvedValueOnce({
      code: "SAVE20",
      itemType: "TOPUP",
      discountType: "PERCENT",
      discountValue: "20.00",
      duration: "once",
      durationInMonths: null,
      items: [
        {
          itemCode: "PACK_S",
          originalAmountUsd: "10.00",
          discountAmountUsd: "0.00",
          finalAmountUsd: "10.00",
          eligible: false,
          reasonCode: "PROMO_CODE_MIN_AMOUNT_NOT_MET",
        },
        {
          itemCode: "PACK_L",
          originalAmountUsd: "50.00",
          discountAmountUsd: "10.00",
          finalAmountUsd: "40.00",
          eligible: true,
          reasonCode: null,
        },
      ],
    });
    vi.mocked(createWalletTopupCheckout).mockResolvedValue({
      checkoutUrl: "https://checkout.stripe.com/c/pay/cs_pack",
      creditsGranted: "1050.00",
    } as Awaited<ReturnType<typeof createWalletTopupCheckout>>);
    render(<CreditPackGrid creditPacks={packs} feedback={makeFeedback()} />);

    fireEvent.change(screen.getByPlaceholderText(/SAVE20/i), { target: { value: "save20" } });
    fireEvent.click(screen.getByRole("button", { name: "Áp mã giảm" }));

    expect(await screen.findByText("$40.00")).toBeInTheDocument();
    expect(screen.getByText("Tiết kiệm $10.00")).toBeInTheDocument();
    expect(
      screen.getByText(/Mã không áp dụng cho gói này: Giá trị đơn hàng chưa đạt mức tối thiểu/)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Mua Large Pack" }));
    await waitFor(() =>
      expect(createWalletTopupCheckout).toHaveBeenCalledWith("PACK_L", { promoCode: "SAVE20" })
    );

    fireEvent.click(screen.getByRole("button", { name: "Mua Starter Pack" }));
    await waitFor(() => expect(createWalletTopupCheckout).toHaveBeenLastCalledWith("PACK_S"));
  });
});
