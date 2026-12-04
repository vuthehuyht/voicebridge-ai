import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import type { WalletDetail } from "@/lib/wallet-api";
import { WalletBucketsSummary } from "./wallet-buckets-summary";

const WALLET: WalletDetail = {
  promoCredits: "200.00",
  promoExpiresAt: "2026-12-15T00:00:00Z",
  planCredits: "1800.00",
  planCreditsExpiresAt: null,
  topupCredits: "500.00",
  totalCredits: "2500.00",
  autoDegradeTts: false,
  autoTopupEnabled: false,
  autoTopupThresholdCredits: null,
  autoTopupPackCode: null,
  defaultPaymentMethodId: null,
};

describe("WalletBucketsSummary", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("shows the total and each bucket with its expiry wording", () => {
    render(<WalletBucketsSummary wallet={WALLET} />);

    expect(screen.getByText("Hết hạn: 15/12/2026")).toBeInTheDocument();
    expect(screen.getByText("Theo chu kỳ gói trả phí")).toBeInTheDocument();
    expect(screen.getByText("Bảo toàn 100%, không bao giờ hết hạn")).toBeInTheDocument();
    expect(screen.getByText(/2[.,]500/)).toBeInTheDocument();
  });

  it("falls back to the /me wallet balance when no wallet detail is available", () => {
    render(
      <WalletBucketsSummary
        wallet={{ balance: "75.00", autoDegradeTts: false, autoTopupEnabled: false }}
      />
    );

    expect(screen.getByText("Chưa có hạn dùng")).toBeInTheDocument();
    expect(screen.getAllByText(/75/).length).toBeGreaterThan(0);
  });

  it("explains the missing wallet instead of showing a fake 0 Cr balance", () => {
    render(<WalletBucketsSummary wallet={null} />);

    expect(screen.getByText(/Không thể hiển thị số dư ví Credit 3 ngăn/)).toBeInTheDocument();
  });

  it("renders English bucket labels when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <WalletBucketsSummary wallet={WALLET} />
      </I18nProvider>
    );

    expect(screen.getByText("Per paid billing cycle")).toBeInTheDocument();
    expect(screen.getByText("100% preserved, never expires")).toBeInTheDocument();
  });
});
