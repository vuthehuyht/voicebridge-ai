import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { type WalletDetail, redeemPromoCode } from "@/lib/wallet-api";
import { PromoCodeForm } from "./promo-code-form";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", () => ({ redeemPromoCode: vi.fn() }));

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

describe("PromoCodeForm", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("upper-cases the code, redeems the trimmed value and clears the input", async () => {
    const wallet = { promoCredits: "500.00" } as WalletDetail;
    vi.mocked(redeemPromoCode).mockResolvedValue({
      code: "LAUNCH500",
      creditsGranted: "500.00",
      promoExpiresAt: null,
      wallet,
    });
    const onWalletChange = vi.fn();
    const feedback = makeFeedback();
    render(<PromoCodeForm onWalletChange={onWalletChange} feedback={feedback} />);

    const input = screen.getByRole("textbox", { name: "Mã khuyến mãi" });
    fireEvent.change(input, { target: { value: " launch500 " } });
    expect(input).toHaveValue(" LAUNCH500 ");
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng" }));

    await waitFor(() => expect(onWalletChange).toHaveBeenCalledWith(wallet));
    expect(redeemPromoCode).toHaveBeenCalledWith("LAUNCH500");
    expect(input).toHaveValue("");
    expect(feedback.statusText).toHaveBeenCalledWith(expect.stringContaining("LAUNCH500"));
  });

  it("keeps the submit button disabled for a blank code", () => {
    render(<PromoCodeForm onWalletChange={vi.fn()} feedback={makeFeedback()} />);

    fireEvent.change(screen.getByRole("textbox", { name: "Mã khuyến mãi" }), {
      target: { value: "   " },
    });

    expect(screen.getByRole("button", { name: "Áp dụng" })).toBeDisabled();
  });

  it("reports a rejected code", async () => {
    vi.mocked(redeemPromoCode).mockRejectedValue(
      new ApiError(409, "PROMO_CODE_ALREADY_REDEEMED", "Promo code has already been redeemed")
    );
    const feedback = makeFeedback();
    render(<PromoCodeForm onWalletChange={vi.fn()} feedback={feedback} />);

    fireEvent.change(screen.getByRole("textbox", { name: "Mã khuyến mãi" }), {
      target: { value: "USED" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Áp dụng" }));

    await waitFor(() =>
      expect(feedback.errorText).toHaveBeenCalledWith("Bạn đã sử dụng mã khuyến mãi này trước đó.")
    );
  });
});
