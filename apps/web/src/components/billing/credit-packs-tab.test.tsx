import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";
import { CreditPacksTab } from "./credit-packs-tab";

vi.mock("@/lib/wallet-api", () => ({ listPaymentMethods: vi.fn() }));

function makeFeedback() {
  return { showError: vi.fn(), showStatus: vi.fn(), clear: vi.fn(), clearError: vi.fn() };
}

describe("CreditPacksTab", () => {
  it("uses the /me wallet fallback, hides packs that failed to load and gates paid features", () => {
    render(
      <CreditPacksTab
        walletDetail={null}
        fallbackWallet={{ balance: "42.00", autoDegradeTts: false, autoTopupEnabled: false }}
        creditPacks={null}
        entitlements={DEFAULT_FREE_ENTITLEMENTS}
        onWalletChange={vi.fn()}
        feedback={makeFeedback()}
      />
    );

    expect(screen.getByText("Tổng số dư ví Credit 3 ngăn")).toBeInTheDocument();
    expect(screen.queryByText(/Gói nạp lẻ cố định qua Stripe/)).toBeNull();
    expect(screen.getByRole("textbox", { name: "Mã khuyến mãi" })).toBeInTheDocument();
    expect(screen.getByRole("switch", { name: "Tự động hạ cấp TTS" })).toBeDisabled();
    expect(screen.getByText("Mở khóa từ gói BUSINESS+")).toBeInTheDocument();
  });
});
