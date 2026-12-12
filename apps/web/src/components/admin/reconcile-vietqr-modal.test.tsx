import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminTransactionItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { ReconcileVietqrModal } from "./reconcile-vietqr-modal";

const mockTx: AdminTransactionItem = {
  id: "tx-uuid-1",
  transactionId: "TR123456",
  hostId: "host-1",
  hostEmail: "host@example.com",
  hostFullName: "Host User",
  type: "TOPUP",
  provider: "VIETQR",
  status: "PENDING",
  amountUsd: 10,
  creditsGranted: 1000,
  bonusCredits: 0,
  bucket: "TOPUP",
  bankRefCode: null,
  refundId: null,
  creditsClawedBack: null,
  reviewFlags: [],
  createdAt: "2026-12-11T00:00:00Z",
  completedAt: null,
  vatInfo: null,
};

describe("ReconcileVietqrModal", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("validates bankRefCode and reason before invoking onConfirm", () => {
    const onConfirm = vi.fn();
    render(
      <I18nProvider>
        <ReconcileVietqrModal transaction={mockTx} onClose={vi.fn()} onConfirm={onConfirm} />
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Confirm Reconcile" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/at least 2 characters/i);
    expect(onConfirm).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Bank Statement Reference Code"), {
      target: { value: "  FT2634500192  " },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Matched bank statement" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Reconcile" }));

    expect(onConfirm).toHaveBeenCalledWith("tx-uuid-1", {
      bankRefCode: "FT2634500192",
      reason: "Matched bank statement",
    });
  });
});
