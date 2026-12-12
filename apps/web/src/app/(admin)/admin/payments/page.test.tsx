import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  exportAdminTransactionsCsv,
  listAdminTransactions,
  reconcileAdminTransaction,
  refundAdminTransaction,
} from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminPaymentsPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  listAdminTransactions: vi.fn(),
  exportAdminTransactionsCsv: vi.fn(),
  reconcileAdminTransaction: vi.fn(),
  refundAdminTransaction: vi.fn(),
}));

describe("AdminPaymentsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(listAdminTransactions).mockResolvedValue({
      items: [
        {
          id: "tx-1",
          transactionId: "TR900001",
          hostId: "h-1",
          hostEmail: "vietqr@example.com",
          hostFullName: "VietQR Host",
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
          reviewFlags: ["LATE_TRANSFER"],
          createdAt: "2026-12-11T00:00:00Z",
          completedAt: null,
          vatInfo: {
            companyName: "Acme VN",
            taxCode: "0101234567",
            address: "Hanoi",
          },
        },
        {
          id: "tx-2",
          transactionId: "chk_stripe_1",
          hostId: "h-2",
          hostEmail: "stripe@example.com",
          hostFullName: "Stripe Host",
          type: "SUBSCRIPTION",
          provider: "STRIPE",
          status: "SUCCEEDED",
          amountUsd: 19,
          creditsGranted: 1800,
          bonusCredits: 0,
          bucket: "PLAN",
          bankRefCode: null,
          refundId: null,
          creditsClawedBack: null,
          reviewFlags: [],
          createdAt: "2026-12-11T00:05:00Z",
          completedAt: "2026-12-11T00:06:00Z",
          vatInfo: null,
        },
      ],
      total: 2,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders transactions, reconciles VietQR, refunds Stripe, and exports CSV", async () => {
    vi.mocked(reconcileAdminTransaction).mockResolvedValue({
      transaction: {
        id: "tx-1",
        transactionId: "TR900001",
        hostId: "h-1",
        hostEmail: "vietqr@example.com",
        hostFullName: "VietQR Host",
        type: "TOPUP",
        provider: "VIETQR",
        status: "SUCCEEDED",
        amountUsd: 10,
        creditsGranted: 1000,
        bonusCredits: 0,
        bucket: "TOPUP",
        bankRefCode: "FT2601",
        refundId: null,
        creditsClawedBack: null,
        reviewFlags: [],
        createdAt: "2026-12-11T00:00:00Z",
        completedAt: "2026-12-11T01:00:00Z",
        vatInfo: null,
      },
      creditsDelta: 1000,
      walletTotalCredits: 1000,
    });

    vi.mocked(refundAdminTransaction).mockResolvedValue({
      transaction: {
        id: "tx-2",
        transactionId: "chk_stripe_1",
        hostId: "h-2",
        hostEmail: "stripe@example.com",
        hostFullName: "Stripe Host",
        type: "SUBSCRIPTION",
        provider: "STRIPE",
        status: "REFUNDED",
        amountUsd: 19,
        creditsGranted: 1800,
        bonusCredits: 0,
        bucket: "PLAN",
        bankRefCode: null,
        refundId: "re_mock_1",
        creditsClawedBack: 1800,
        reviewFlags: [],
        createdAt: "2026-12-11T00:05:00Z",
        completedAt: "2026-12-11T00:06:00Z",
        vatInfo: null,
      },
      creditsDelta: -1800,
      walletTotalCredits: 0,
    });

    const originalCreateObjectUrl = URL.createObjectURL;
    const originalRevokeObjectUrl = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:csv");
    URL.revokeObjectURL = vi.fn();
    vi.mocked(exportAdminTransactionsCsv).mockResolvedValue(new Blob(["TransactionID\n"]));

    try {
      render(
        <I18nProvider>
          <AdminPaymentsPage />
        </I18nProvider>
      );

      expect(await screen.findByText("TR900001")).toBeInTheDocument();
      expect(screen.getByText(/0101234567/)).toBeInTheDocument();
      // Money that arrived but was not credited is visible to the admin.
      expect(screen.getAllByTestId("review-flag").map((el) => el.textContent)).toEqual([
        "Late transfer",
      ]);

      // Reconcile VietQR
      fireEvent.click(screen.getByRole("button", { name: "Reconcile VietQR" }));
      fireEvent.change(screen.getByLabelText("Bank Statement Reference Code"), {
        target: { value: "FT2601" },
      });
      fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
        target: { value: "Matched bank ref" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Confirm Reconcile" }));

      await waitFor(() => {
        expect(reconcileAdminTransaction).toHaveBeenCalledWith("tx-1", {
          bankRefCode: "FT2601",
          reason: "Matched bank ref",
        });
      });

      // Refund Stripe
      const stripeRow = screen.getByText("chk_stripe_1").closest("tr");
      expect(stripeRow).not.toBeNull();
      fireEvent.click(within(stripeRow as HTMLElement).getByRole("button", { name: "Refund" }));
      fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
        target: { value: "Customer requested refund" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Issue Refund" }));

      await waitFor(() => {
        expect(refundAdminTransaction).toHaveBeenCalledWith("tx-2", {
          deductCredits: true,
          reason: "Customer requested refund",
        });
      });

      // Typing in search box does not trigger auto-fetch until Filter is submitted
      fireEvent.change(screen.getByPlaceholderText("Search tx ID, host email, or name..."), {
        target: { value: "TR900001" },
      });
      expect(listAdminTransactions).toHaveBeenCalledTimes(1);

      // Export CSV (no page/pageSize sent)
      fireEvent.click(screen.getByRole("button", { name: "Export CSV (VAT)" }));
      await waitFor(() => {
        expect(exportAdminTransactionsCsv).toHaveBeenCalledWith({
          q: undefined,
          provider: undefined,
          status: undefined,
          dateFrom: undefined,
          dateTo: undefined,
        });
      });
    } finally {
      URL.createObjectURL = originalCreateObjectUrl;
      URL.revokeObjectURL = originalRevokeObjectUrl;
    }
  });
});
