import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type WalletDetail,
  confirmPaymentMethod,
  createPaymentMethodSetupIntent,
  getMyWallet,
  listPaymentMethods,
  updateAutoTopup,
} from "@/lib/wallet-api";
import { AutoTopupSection } from "./auto-topup-section";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", () => ({
  confirmPaymentMethod: vi.fn(),
  createPaymentMethodSetupIntent: vi.fn(),
  deletePaymentMethod: vi.fn(),
  getMyWallet: vi.fn(),
  listPaymentMethods: vi.fn(),
  updateAutoTopup: vi.fn(),
}));

vi.mock("./stripe-card-modal", () => ({
  StripeCardModal: ({ isOpen, clientSecret }: { isOpen: boolean; clientSecret: string | null }) =>
    isOpen ? <div role="dialog" aria-label="Stripe Card Modal" data-secret={clientSecret} /> : null,
}));

const WALLET = {
  autoTopupEnabled: false,
  autoTopupThresholdCredits: "300.00",
  autoTopupPackCode: "PACK_M",
} as WalletDetail;

const VISA = {
  id: "pm_1",
  brand: "visa",
  last4: "4242",
  expMonth: 4,
  expYear: 2030,
  isDefault: true,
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

function renderSection(isAllowed = true) {
  const onWalletChange = vi.fn();
  const feedback = makeFeedback();
  render(
    <AutoTopupSection
      walletDetail={WALLET}
      isAllowed={isAllowed}
      onWalletChange={onWalletChange}
      feedback={feedback}
    />
  );
  return { onWalletChange, feedback };
}

describe("AutoTopupSection", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows only the BUSINESS+ upsell below the entitlement and never lists cards", () => {
    renderSection(false);

    expect(screen.getByText("Mở khóa từ gói BUSINESS+")).toBeInTheDocument();
    expect(screen.queryByText("Cấu hình Auto Top-up")).toBeNull();
    expect(listPaymentMethods).not.toHaveBeenCalled();
  });

  it("lists saved cards and seeds the form from the wallet settings", async () => {
    vi.mocked(listPaymentMethods).mockResolvedValue({ items: [VISA] } as never);
    renderSection();

    expect(await screen.findByText(/VISA •••• 4242/)).toBeInTheDocument();
    expect(screen.getByText("Hết hạn 04/2030")).toBeInTheDocument();
    expect(screen.getByRole("spinbutton")).toHaveValue(300);
    expect(screen.getByRole("combobox")).toHaveValue("PACK_M");
  });

  it("rejects enabling with a threshold below 100 Cr without calling the API", async () => {
    vi.mocked(listPaymentMethods).mockResolvedValue({ items: [] } as never);
    const { feedback } = renderSection();

    fireEvent.change(screen.getByRole("spinbutton"), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("button", { name: "Bật Auto Top-up" }));

    expect(feedback.errorText).toHaveBeenCalledWith(
      "Ngưỡng kích hoạt Auto Top-up phải từ 100 Cr trở lên."
    );
    expect(updateAutoTopup).not.toHaveBeenCalled();
    await screen.findByText(/Chưa có thẻ nào được lưu/);
  });

  it("saves the Auto Top-up settings with a 2-dp threshold", async () => {
    vi.mocked(listPaymentMethods).mockResolvedValue({ items: [] } as never);
    const updated = { ...WALLET, autoTopupEnabled: true };
    vi.mocked(updateAutoTopup).mockResolvedValue(updated);
    const { onWalletChange } = renderSection();

    fireEvent.click(screen.getByRole("button", { name: "Bật Auto Top-up" }));

    await waitFor(() => expect(onWalletChange).toHaveBeenCalledWith(updated));
    expect(updateAutoTopup).toHaveBeenCalledWith({
      enabled: true,
      thresholdCredits: "300.00",
      packCode: "PACK_M",
    });
  });

  it("opens the Stripe card modal for a live SetupIntent", async () => {
    vi.mocked(listPaymentMethods).mockResolvedValue({ items: [] } as never);
    vi.mocked(createPaymentMethodSetupIntent).mockResolvedValue({
      setupIntentId: "seti_live_123",
      clientSecret: "seti_live_123_secret",
      customerId: "cus_1",
    });
    renderSection();

    fireEvent.click(screen.getByRole("button", { name: "+ Liên kết thẻ Stripe" }));

    expect(await screen.findByRole("dialog", { name: "Stripe Card Modal" })).toHaveAttribute(
      "data-secret",
      "seti_live_123_secret"
    );
    expect(confirmPaymentMethod).not.toHaveBeenCalled();
  });

  it("auto-confirms an offline mock SetupIntent and refreshes the wallet", async () => {
    vi.mocked(listPaymentMethods).mockResolvedValue({ items: [] } as never);
    vi.mocked(createPaymentMethodSetupIntent).mockResolvedValue({
      setupIntentId: "seti_mock_abcdefgh",
      clientSecret: "secret",
      customerId: "cus_1",
    });
    vi.mocked(confirmPaymentMethod).mockResolvedValue(VISA as never);
    vi.mocked(getMyWallet).mockResolvedValue(WALLET);
    const { onWalletChange, feedback } = renderSection();

    fireEvent.click(screen.getByRole("button", { name: "+ Liên kết thẻ Stripe" }));

    await waitFor(() => expect(onWalletChange).toHaveBeenCalledWith(WALLET));
    expect(confirmPaymentMethod).toHaveBeenCalledWith("pm_mock_abcdefgh");
    expect(feedback.statusText).toHaveBeenCalledWith(expect.stringContaining("VISA •••• 4242"));
  });
});
