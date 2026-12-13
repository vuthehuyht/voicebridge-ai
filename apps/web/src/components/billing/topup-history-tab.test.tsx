import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import {
  type TopupTransactionItem,
  downloadTransactionReceipt,
  listTopupHistory,
} from "@/lib/wallet-api";
import { TopupHistoryTab } from "./topup-history-tab";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", () => ({
  downloadTransactionReceipt: vi.fn(),
  listTopupHistory: vi.fn(),
}));
vi.mock("@/lib/download", () => ({ saveBlobAs: vi.fn() }));

const TX: TopupTransactionItem = {
  id: "tx-1",
  transactionId: "stripe_tx_1",
  type: "TOP_UP",
  provider: "STRIPE",
  status: "SUCCEEDED",
  amountUsd: "10.00",
  creditsGranted: "1050.00",
  bonusCredits: "50.00",
  bucket: "TOPUP",
  planCode: null,
  packCode: "PACK_S",
  receiptUrl: "/api/v1/wallets/me/transactions/tx-1/receipt",
  createdAt: "2026-11-20T08:30:00Z",
  completedAt: "2026-11-20T08:31:00Z",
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

describe("TopupHistoryTab", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("refetches with the selected type filter", async () => {
    vi.mocked(listTopupHistory).mockResolvedValue({ items: [TX], total: 1, page: 1, limit: 25 });
    render(<TopupHistoryTab allowVatInvoice={false} reloadNonce={0} feedback={makeFeedback()} />);

    expect(await screen.findByText("PACK_S")).toBeInTheDocument();
    fireEvent.change(screen.getByRole("combobox", { name: "Lọc loại giao dịch" }), {
      target: { value: "AUTO_TOP_UP" },
    });

    await waitFor(() =>
      expect(listTopupHistory).toHaveBeenLastCalledWith({ type: "AUTO_TOP_UP", page: 1, limit: 25 })
    );
  });

  it("downloads a VAT receipt PDF when the plan allows VAT invoices", async () => {
    vi.mocked(listTopupHistory).mockResolvedValue({ items: [TX], total: 1, page: 1, limit: 25 });
    const blob = new Blob(["%PDF"]);
    vi.mocked(downloadTransactionReceipt).mockResolvedValue(blob);
    const feedback = makeFeedback();
    render(<TopupHistoryTab allowVatInvoice reloadNonce={0} feedback={feedback} />);

    fireEvent.click(await screen.findByRole("button", { name: "VAT PDF" }));

    await waitFor(() => expect(saveBlobAs).toHaveBeenCalledWith(blob, "receipt-stripe_tx_1.pdf"));
    expect(downloadTransactionReceipt).toHaveBeenCalledWith("tx-1", { vat: true });
    expect(feedback.clearError).toHaveBeenCalled();
  });

  it("reports a failed history load through the page banner", async () => {
    vi.mocked(listTopupHistory).mockRejectedValue(
      new ApiError(500, "INTERNAL", "Lỗi máy chủ.")
    );
    const feedback = makeFeedback();
    render(<TopupHistoryTab allowVatInvoice={false} reloadNonce={0} feedback={feedback} />);

    await waitFor(() =>
      expect(feedback.errorText).toHaveBeenCalledWith("Không thể tải lịch sử nạp tiền.")
    );
    expect(screen.getByText("Chưa có giao dịch nạp tiền nào.")).toBeInTheDocument();
  });
});
