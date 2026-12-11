import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ApiError } from "@/lib/api-base";
import {
  adjustAdminHostWallet,
  assignAdminHostSubscription,
  getAdminHostDetail,
  retryAdminRoomExport,
  revokeAdminShareLink,
  updateAdminHostStatus,
} from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminHostDetailPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/admin/hosts/host-99",
}));

vi.mock("@/lib/admin-api", () => ({
  getAdminHostDetail: vi.fn(),
  updateAdminHostStatus: vi.fn(),
  assignAdminHostSubscription: vi.fn(),
  adjustAdminHostWallet: vi.fn(),
  retryAdminRoomExport: vi.fn(),
  revokeAdminShareLink: vi.fn(),
}));

describe("AdminHostDetailPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(getAdminHostDetail).mockResolvedValue({
      id: "host-99",
      email: "host99@example.com",
      role: "HOST",
      status: "ACTIVE",
      createdAt: "2026-12-01T00:00:00Z",
      profile: {
        fullName: "Host NinetyNine",
        phoneNumber: "0900000099",
        timezone: "Asia/Ho_Chi_Minh",
        companyName: "ACME Ltd",
        taxCode: "0101234567",
        companyAddress: "Hanoi",
        stripeCustomerId: "cus_99",
      },
      subscription: {
        planCode: "PRO",
        planName: "Pro",
        status: "ACTIVE",
        paymentProvider: "STRIPE",
        currentPeriodStart: "2026-12-01T00:00:00Z",
        currentPeriodEnd: "2027-01-01T00:00:00Z",
        cancelAtPeriodEnd: false,
      },
      wallet: {
        promoCredits: 50,
        promoExpiresAt: null,
        planCredits: 100,
        planCreditsExpiresAt: null,
        topupCredits: 200,
        totalCredits: 350,
        autoDegradeTts: true,
        autoTopupEnabled: false,
      },
      promoGrants: [],
      recentTransactions: [],
      recentRooms: [
        {
          id: "rm-fail",
          roomCode: "RM99",
          title: "Keynote",
          mode: "BROADCAST",
          status: "ENDED",
          totalCreditsUsed: 25,
          totalDurationSec: 600,
          exportStatus: "FAILED",
          exportError: "S3 503",
          createdAt: "2026-12-05T00:00:00Z",
          shareLinks: [
            {
              id: "lnk-1",
              tokenHint: "tok99",
              expiresAt: "2026-12-19T00:00:00Z",
              revokedAt: null,
              accessCount: 2,
            },
          ],
        },
      ],
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("reads hostId from pathname and supports status, B2B plan, wallet, and rescue actions", async () => {
    vi.mocked(updateAdminHostStatus).mockResolvedValue({
      hostId: "host-99",
      status: "SUSPENDED",
      endedRoomIds: [],
    });
    vi.mocked(assignAdminHostSubscription).mockResolvedValue({} as never);
    vi.mocked(adjustAdminHostWallet).mockResolvedValue({} as never);
    vi.mocked(retryAdminRoomExport).mockResolvedValue({ roomId: "rm-fail", exportStatus: "PENDING" });
    vi.mocked(revokeAdminShareLink).mockResolvedValue({
      linkId: "lnk-1",
      roomId: "rm-fail",
      revokedAt: "2026-12-10T00:00:00Z",
    });

    render(
      <I18nProvider>
        <AdminHostDetailPage />
      </I18nProvider>
    );

    expect(
      await screen.findByRole("heading", { name: "Host NinetyNine" })
    ).toBeInTheDocument();
    expect(getAdminHostDetail).toHaveBeenCalledWith("host-99");
    expect(screen.getByText("350.00 Cr")).toBeInTheDocument();

    // Suspend host
    fireEvent.click(screen.getByRole("button", { name: "Suspend Account" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "Fraud investigation" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));
    await waitFor(() => {
      expect(updateAdminHostStatus).toHaveBeenCalledWith("host-99", {
        status: "SUSPENDED",
        reason: "Fraud investigation",
      });
    });

    // Assign B2B plan
    fireEvent.click(screen.getByRole("button", { name: "Assign B2B Plan" }));
    fireEvent.change(screen.getByLabelText("Audit reason (3–1000 characters)"), {
      target: { value: "B2B contract signed" },
    });
    fireEvent.click(screen.getAllByRole("button", { name: "Assign B2B Plan" })[1]);
    await waitFor(() => {
      expect(assignAdminHostSubscription).toHaveBeenCalledWith("host-99", {
        planCode: "PRO",
        durationDays: 30,
        grantMonthlyCredits: true,
        reason: "B2B contract signed",
      });
    });

    // Adjust wallet
    fireEvent.click(screen.getByRole("button", { name: "Adjust Credits" }));
    fireEvent.change(screen.getByLabelText("Credits delta (+ credit / - debit)"), {
      target: { value: "100" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (3–1000 characters)"), {
      target: { value: "Goodwill bonus" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Adjustment" }));
    await waitFor(() => {
      expect(adjustAdminHostWallet).toHaveBeenCalledWith("host-99", {
        bucket: "TOPUP",
        creditsDelta: 100,
        reason: "Goodwill bonus",
      });
    });

    // Retry export & Revoke link
    fireEvent.click(screen.getByRole("button", { name: "Retry S3 Export" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "S3 recovered" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));
    await waitFor(() => {
      expect(retryAdminRoomExport).toHaveBeenCalledWith("rm-fail", "S3 recovered");
    });

    fireEvent.click(screen.getByRole("button", { name: "Revoke Link" }));
    fireEvent.change(screen.getByPlaceholderText(/Enter a clear reason/i), {
      target: { value: "Link leaked" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));
    await waitFor(() => {
      expect(revokeAdminShareLink).toHaveBeenCalledWith("lnk-1", "Link leaked");
    });
  });

  it("keeps modal open and surfaces translated API error when runModalMutation fails", async () => {
    vi.mocked(adjustAdminHostWallet).mockRejectedValueOnce(
      new ApiError(400, "ADMIN_INSUFFICIENT_BUCKET_BALANCE", "Insufficient balance")
    );

    render(
      <I18nProvider>
        <AdminHostDetailPage />
      </I18nProvider>
    );

    expect(
      await screen.findByRole("heading", { name: "Host NinetyNine" })
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Adjust Credits" }));
    fireEvent.change(screen.getByLabelText("Credits delta (+ credit / - debit)"), {
      target: { value: "-9999" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (3–1000 characters)"), {
      target: { value: "Overdraft test" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Apply Adjustment" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Insufficient balance in the selected credit bucket/i
    );
    expect(screen.getByRole("dialog")).toBeInTheDocument();
  });
});
