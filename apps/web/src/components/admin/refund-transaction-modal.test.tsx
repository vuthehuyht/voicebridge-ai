import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminTransactionItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { RefundTransactionModal } from "./refund-transaction-modal";

const mockTx: AdminTransactionItem = {
  id: "tx-uuid-2",
  transactionId: "chk_stripe_1",
  hostId: "host-1",
  hostEmail: "host@example.com",
  hostFullName: "Host User",
  type: "TOPUP",
  provider: "STRIPE",
  status: "SUCCEEDED",
  amountUsd: 19,
  creditsGranted: 1800,
  bonusCredits: 0,
  bucket: "TOPUP",
  bankRefCode: null,
  refundId: null,
  creditsClawedBack: null,
  reviewFlags: [],
  createdAt: "2026-12-11T00:00:00Z",
  completedAt: "2026-12-11T00:01:00Z",
  vatInfo: null,
};

describe("RefundTransactionModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates reason and submits deductCredits flag", () => {
    const onConfirm = vi.fn();
    render(
      <I18nProvider>
        <RefundTransactionModal transaction={mockTx} onClose={vi.fn()} onConfirm={onConfirm} />
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Issue Refund" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/3 and 1000/i);
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("checkbox"));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Goodwill refund" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Issue Refund" }));

    expect(onConfirm).toHaveBeenCalledWith("tx-uuid-2", {
      deductCredits: false,
      reason: "Goodwill refund",
    });
  });

  it("displays subscription warning when refunding a SUBSCRIPTION transaction", () => {
    render(
      <I18nProvider>
        <RefundTransactionModal
          transaction={{ ...mockTx, type: "SUBSCRIPTION" }}
          onClose={vi.fn()}
          onConfirm={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByRole("note")).toHaveTextContent(/does not automatically downgrade/i);
  });
});
