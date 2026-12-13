import React from "react";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StripeDiscountInput } from "./stripe-discount-input";

const previewStripePromoMock = vi.fn();

vi.mock("@/lib/wallet-api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("@/lib/wallet-api")>();
  return {
    ...actual,
    previewStripePromo: (...args: unknown[]) => previewStripePromoMock(...args),
  };
});

const PREVIEW = {
  code: "SAVE20",
  itemType: "SUBSCRIPTION" as const,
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
  ],
};

describe("StripeDiscountInput", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("calls previewStripePromo and invokes onApply with normalized promo code", async () => {
    const onApply = vi.fn();
    previewStripePromoMock.mockResolvedValueOnce(PREVIEW);

    render(
      <StripeDiscountInput
        itemType="SUBSCRIPTION"
        appliedPromo={null}
        onApply={onApply}
        onClear={vi.fn()}
      />
    );

    const input = screen.getByPlaceholderText(/SAVE20/i);
    fireEvent.change(input, { target: { value: " save20 " } });
    fireEvent.click(screen.getByRole("button", { name: /Áp mã giảm/i }));

    await waitFor(() =>
      expect(previewStripePromoMock).toHaveBeenCalledWith({
        code: "SAVE20",
        itemType: "SUBSCRIPTION",
      })
    );
    expect(onApply).toHaveBeenCalledWith(PREVIEW);
  });

  it("renders the applied badge with a per-card hint and clears on button click", () => {
    const onClear = vi.fn();
    render(
      <StripeDiscountInput
        itemType="TOPUP"
        appliedPromo={PREVIEW}
        onApply={vi.fn()}
        onClear={onClear}
      />
    );

    expect(screen.getByText(/SAVE20/)).toBeInTheDocument();
    expect(screen.getByText(/Giá sau giảm hiển thị trên từng gói/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Xóa mã/i }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("shows the API error when the code is rejected", async () => {
    previewStripePromoMock.mockRejectedValueOnce(new Error("boom"));
    render(
      <StripeDiscountInput
        itemType="TOPUP"
        appliedPromo={null}
        onApply={vi.fn()}
        onClear={vi.fn()}
      />
    );
    fireEvent.change(screen.getByPlaceholderText(/SAVE20/i), { target: { value: "bad" } });
    fireEvent.click(screen.getByRole("button", { name: /Áp mã giảm/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể áp dụng mã giảm giá này."
    );
  });
});
