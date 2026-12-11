import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createAdminPromo, listAdminPromos, updateAdminPromo } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminPromosPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  listAdminPromos: vi.fn(),
  createAdminPromo: vi.fn(),
  updateAdminPromo: vi.fn(),
}));

describe("AdminPromosPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(listAdminPromos).mockResolvedValue({
      items: [
        {
          id: "promo-1",
          code: "WELCOME50",
          creditAmount: 50,
          maxRedemptions: 100,
          redemptionsCount: 10,
          expiresAt: null,
          isActive: true,
          createdAt: "2026-12-01T00:00:00Z",
          stats: {
            totalCreditsGranted: 500,
            consumedCredits: 300,
            activeRemainingCredits: 150,
            expiredCredits: 50,
            utilizationRatePct: 60,
          },
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders promo analytics, creates new promo, and toggles active status", async () => {
    vi.mocked(createAdminPromo).mockResolvedValue({
      id: "promo-2",
      code: "VIP100",
      creditAmount: 100,
      maxRedemptions: 20,
      redemptionsCount: 0,
      expiresAt: null,
      isActive: true,
      createdAt: "2026-12-11T00:00:00Z",
      stats: {
        totalCreditsGranted: 0,
        consumedCredits: 0,
        activeRemainingCredits: 0,
        expiredCredits: 0,
        utilizationRatePct: 0,
      },
    });
    vi.mocked(updateAdminPromo).mockResolvedValue({
      id: "promo-1",
      code: "WELCOME50",
      creditAmount: 50,
      maxRedemptions: 100,
      redemptionsCount: 10,
      expiresAt: null,
      isActive: false,
      createdAt: "2026-12-01T00:00:00Z",
      stats: {
        totalCreditsGranted: 500,
        consumedCredits: 300,
        activeRemainingCredits: 150,
        expiredCredits: 50,
        utilizationRatePct: 60,
      },
    });

    render(
      <I18nProvider>
        <AdminPromosPage />
      </I18nProvider>
    );

    expect(await screen.findByText("WELCOME50")).toBeInTheDocument();
    expect(screen.getByText("60.0%")).toBeInTheDocument();

    // Create promo
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));
    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "VIP100" },
    });
    fireEvent.change(screen.getByLabelText("Credits per Redemption"), {
      target: { value: "100" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "New VIP campaign" },
    });
    const submitButtons = screen.getAllByRole("button", { name: "Create Promo" });
    fireEvent.click(submitButtons[submitButtons.length - 1]);

    await waitFor(() => {
      expect(createAdminPromo).toHaveBeenCalledWith(
        expect.objectContaining({ code: "VIP100", creditAmount: 100 })
      );
    });

    // Quick deactivate with audit reason
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Pause promo" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));

    await waitFor(() => {
      expect(updateAdminPromo).toHaveBeenCalledWith("promo-1", {
        isActive: false,
        reason: "Pause promo",
      });
    });
  });
});
