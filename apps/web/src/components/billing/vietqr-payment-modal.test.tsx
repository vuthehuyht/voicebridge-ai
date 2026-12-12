import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { getWalletTransactionStatus } from "@/lib/wallet-api";
import { VietQrPaymentModal } from "./vietqr-payment-modal";

vi.mock("@/lib/wallet-api", () => ({
  getWalletTransactionStatus: vi.fn(),
}));

const mockSession = {
  sessionId: null,
  checkoutUrl: null,
  transactionId: "TR482910",
  provider: "VIETQR",
  amountUsd: "19.00",
  creditsGranted: "2000.00",
  bonusCredits: "0.00",
  txCode: "TR482910",
  qrCodeDataUrl: "data:image/png;base64,iVBORw0KGgo=",
  qrPayload: "000201",
  amountVnd: 484500,
  exchangeRate: 25500,
  bankName: "TPBank",
  bankBin: "970423",
  accountNumber: "0000000001",
  accountName: "Tai khoan test",
  expiresAt: new Date(Date.now() + 10 * 60 * 1000).toISOString(),
};

describe("VietQrPaymentModal", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    vi.clearAllMocks();
    setCurrentLocale("en");
  });

  afterEach(() => {
    vi.useRealTimers();
    resetLocaleStoreForTests();
  });

  it("renders QR details and polls until SUCCEEDED", async () => {
    const onPaid = vi.fn();
    const onClose = vi.fn();
    vi.mocked(getWalletTransactionStatus).mockResolvedValueOnce({
      transactionId: "TR482910",
      provider: "VIETQR",
      type: "SUBSCRIPTION",
      status: "SUCCEEDED",
      amountUsd: "19.00",
      amountVnd: 484500,
      creditsGranted: "2000.00",
      bonusCredits: "0.00",
      expiresAt: mockSession.expiresAt,
      completedAt: new Date().toISOString(),
    });

    render(
      <I18nProvider>
        <VietQrPaymentModal session={mockSession} onClose={onClose} onPaid={onPaid} />
      </I18nProvider>
    );

    expect(screen.getByText("TR482910")).toBeInTheDocument();
    expect(screen.getByText(/TPBank \(970423\)/)).toBeInTheDocument();
    expect(screen.getByText("0000000001")).toBeInTheDocument();

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });

    expect(getWalletTransactionStatus).toHaveBeenCalledWith("TR482910");
    expect(onPaid).toHaveBeenCalledTimes(1);
    expect(screen.getByText("VietQR Payment Confirmed!")).toBeInTheDocument();
  });

  it("shows expired state and triggers onRegenerate when EXPIRED", async () => {
    const onRegenerate = vi.fn();
    vi.mocked(getWalletTransactionStatus).mockResolvedValueOnce({
      transactionId: "TR482910",
      provider: "VIETQR",
      type: "TOP_UP",
      status: "EXPIRED",
      amountUsd: "10.00",
      amountVnd: 255000,
      creditsGranted: "1000.00",
      bonusCredits: "0.00",
      expiresAt: mockSession.expiresAt,
      completedAt: null,
    });

    render(
      <I18nProvider>
        <VietQrPaymentModal
          session={mockSession}
          onClose={vi.fn()}
          onPaid={vi.fn()}
          onRegenerate={onRegenerate}
        />
      </I18nProvider>
    );

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });

    expect(screen.getByText("VietQR Code Expired")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Generate New QR" }));
    expect(onRegenerate).toHaveBeenCalledTimes(1);
  });

  it("keeps polling interval stable across parent rerenders and closes on Escape", async () => {
    const onPaid = vi.fn();
    const onClose = vi.fn();
    vi.mocked(getWalletTransactionStatus)
      .mockResolvedValueOnce({
        transactionId: "TR482910",
        provider: "VIETQR",
        type: "TOP_UP",
        status: "PENDING",
        amountUsd: "10.00",
        amountVnd: 255000,
        creditsGranted: "1000.00",
        bonusCredits: "0.00",
        expiresAt: mockSession.expiresAt,
        completedAt: null,
      })
      .mockResolvedValueOnce({
        transactionId: "TR482910",
        provider: "VIETQR",
        type: "TOP_UP",
        status: "SUCCEEDED",
        amountUsd: "10.00",
        amountVnd: 255000,
        creditsGranted: "1000.00",
        bonusCredits: "0.00",
        expiresAt: mockSession.expiresAt,
        completedAt: new Date().toISOString(),
      });

    const { rerender } = render(
      <I18nProvider>
        <VietQrPaymentModal session={mockSession} onClose={onClose} onPaid={() => onPaid()} />
      </I18nProvider>
    );

    // Rerender with a fresh inline onPaid callback after 1.5s; 3s interval must NOT reset.
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1500);
    });
    rerender(
      <I18nProvider>
        <VietQrPaymentModal session={mockSession} onClose={onClose} onPaid={() => onPaid()} />
      </I18nProvider>
    );
    await act(async () => {
      await vi.advanceTimersByTimeAsync(1600);
    });
    expect(getWalletTransactionStatus).toHaveBeenCalledTimes(1);

    await act(async () => {
      await vi.advanceTimersByTimeAsync(3100);
    });
    expect(onPaid).toHaveBeenCalledTimes(1);

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
