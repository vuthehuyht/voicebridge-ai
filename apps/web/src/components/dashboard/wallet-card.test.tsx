import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { WalletCard } from "./wallet-card";
import type { CreditPackItem } from "@/lib/plan-api";

const SAMPLE_PACKS: CreditPackItem[] = [
  {
    code: "PACK_M",
    name: "Growth Pack",
    priceUsd: "30.00",
    baseCredits: "3000.00",
    bonusPct: 5,
    bonusCredits: "150.00",
    totalCredits: "3150.00",
    sortOrder: 2,
  },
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
];

describe("WalletCard", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("defaults to fail-closed FREE state with 1-on-1 estimate and locked Auto Top-up", () => {
    const onToggle = vi.fn();
    render(
      <WalletCard
        balance={75}
        buckets={{
          promoCredits: 75,
          promoExpiresAt: "2026-12-20T00:00:00Z",
          planCredits: 0,
          planCreditsExpiresAt: null,
          topupCredits: 0,
        }}
        autoTopUp={false}
        onToggleAutoTopUp={onToggle}
        onTopUpConfirm={vi.fn()}
      />
    );

    expect(screen.getByTestId("wallet-plan-badge")).toHaveTextContent("Gói Free");
    expect(screen.getByText(/Ước tính ~15 phút 1-on-1 \(2 người\)/i)).toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent(/Số dư dưới 100 Cr/i);

    const autoTopUpSwitch = screen.getByRole("switch", { name: "Auto Top-up" });
    expect(autoTopUpSwitch).toBeDisabled();
    expect(screen.getByText("BUSINESS+")).toBeInTheDocument();
    fireEvent.click(autoTopUpSwitch);
    expect(onToggle).not.toHaveBeenCalled();
  });

  it("renders all 3 non-zero buckets with expiry dates, supports Auto Top-up toggle and bonus pack modal", async () => {
    const onToggle = vi.fn();
    const onTopUpConfirm = vi.fn().mockResolvedValue(undefined);

    render(
      <WalletCard
        balance={2050}
        buckets={{
          promoCredits: 50,
          promoExpiresAt: "2026-12-10T00:00:00Z",
          planCredits: 1800,
          planCreditsExpiresAt: "2026-12-01T00:00:00Z",
          topupCredits: 200,
        }}
        planCode="BUSINESS"
        planName="Business"
        topupBonusPct={5}
        creditPacks={SAMPLE_PACKS}
        allowBroadcast={true}
        allowAutoTopup={true}
        autoTopUp={false}
        onToggleAutoTopUp={onToggle}
        onTopUpConfirm={onTopUpConfirm}
      />
    );

    expect(screen.getByText(/Ước tính ~410 phút Broadcast/i)).toBeInTheDocument();
    expect(screen.getByTestId("bucket-promo")).toHaveTextContent("50 Cr");
    expect(screen.getByTestId("bucket-promo")).toHaveTextContent(/HSD /i);
    expect(screen.getByTestId("bucket-plan")).toHaveTextContent("1.800 Cr");
    expect(screen.getByTestId("bucket-plan")).toHaveTextContent(/Làm mới /);
    expect(screen.getByTestId("bucket-topup")).toHaveTextContent("200 Cr");

    const autoTopUpSwitch = screen.getByRole("switch", { name: "Auto Top-up" });
    expect(autoTopUpSwitch).toBeEnabled();
    fireEvent.click(autoTopUpSwitch);
    expect(onToggle).toHaveBeenCalledWith(true);

    // Open quick top-up modal and verify packs are sorted with bonus credits & vi-VN VND conversion
    fireEvent.click(screen.getByRole("button", { name: /nạp tiền nhanh/i }));
    expect(screen.getByText(/\+5% Credit khi nạp lẻ/i)).toBeInTheDocument();
    expect(screen.getByText("+50 Cr bonus")).toBeInTheDocument();
    expect(screen.getByText("+150 Cr bonus")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /chuyển khoản vietqr/i }));
    expect(screen.getByText(/tạo mã vietqr động/i)).toBeInTheDocument();
    expect(screen.getByText(/255\.000 VND/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /3\.150 Cr/i }));
    fireEvent.click(screen.getByRole("button", { name: /xác nhận nạp 3\.150 Cr/i }));
    await waitFor(() => {
      expect(onTopUpConfirm).toHaveBeenCalledWith(3150, "vietqr", "PACK_M");
    });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows low balance alert at 0 Cr and closes modal on Escape", () => {
    render(
      <WalletCard
        balance={0}
        buckets={{ promoCredits: 0, planCredits: 0, topupCredits: 0 }}
        autoTopUp={false}
        onToggleAutoTopUp={vi.fn()}
        onTopUpConfirm={vi.fn()}
      />
    );

    expect(screen.getByRole("alert")).toHaveTextContent(/Số dư dưới 100 Cr/i);
    fireEvent.click(screen.getByRole("button", { name: /nạp tiền nhanh/i }));
    expect(screen.getByRole("dialog", { name: /nạp tiền vào ví host/i })).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("renders English labels, date format, and VietQR number format when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <WalletCard
          balance={75}
          buckets={{
            promoCredits: 75,
            promoExpiresAt: "2026-12-20T00:00:00Z",
            planCredits: 0,
            planCreditsExpiresAt: null,
            topupCredits: 0,
          }}
          creditPacks={SAMPLE_PACKS}
          autoTopUp={false}
          onToggleAutoTopUp={vi.fn()}
          onTopUpConfirm={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("Available wallet balance")).toBeInTheDocument();
    expect(screen.getByTestId("bucket-promo")).toHaveTextContent("Exp 12/20/2026");

    fireEvent.click(screen.getByRole("button", { name: "Quick Top-up (Stripe / VietQR)" }));
    fireEvent.click(screen.getByRole("button", { name: "VietQR Bank Transfer" }));
    expect(screen.getByText(/255,000 VND/)).toBeInTheDocument();
  });
});
