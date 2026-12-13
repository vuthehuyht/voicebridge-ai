import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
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
          promoType: "CREDIT_GRANT",
          creditAmount: 50,
          discountType: null,
          discountValue: null,
          appliesTo: null,
          minAmountUsd: null,
          duration: null,
          durationInMonths: null,
          stripeCouponId: null,
          stripePromotionCodeId: null,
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
      promoType: "CREDIT_GRANT",
      creditAmount: 100,
      discountType: null,
      discountValue: null,
      appliesTo: null,
      minAmountUsd: null,
      duration: null,
      durationInMonths: null,
      stripeCouponId: null,
      stripePromotionCodeId: null,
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
      promoType: "CREDIT_GRANT",
      creditAmount: 50,
      discountType: null,
      discountValue: null,
      appliesTo: null,
      minAmountUsd: null,
      duration: null,
      durationInMonths: null,
      stripeCouponId: null,
      stripePromotionCodeId: null,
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

    // Create STRIPE_DISCOUNT promo
    fireEvent.click(screen.getByRole("button", { name: "Create Promo" }));
    fireEvent.change(screen.getByLabelText("Promo Code Type"), {
      target: { value: "STRIPE_DISCOUNT" },
    });
    fireEvent.change(screen.getByLabelText("Promo Code (3-32 chars A-Z, 0-9, -, _)"), {
      target: { value: "STRIPE25" },
    });
    fireEvent.change(screen.getByLabelText("Discount Value"), {
      target: { value: "25" },
    });
    fireEvent.change(screen.getByLabelText("Applies To"), {
      target: { value: "SUBSCRIPTION" },
    });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Stripe 25% promo" },
    });
    const submitStripeBtns = screen.getAllByRole("button", { name: "Create Promo" });
    fireEvent.click(submitStripeBtns[submitStripeBtns.length - 1]);

    await waitFor(() => {
      expect(createAdminPromo).toHaveBeenCalledWith(
        expect.objectContaining({
          code: "STRIPE25",
          promoType: "STRIPE_DISCOUNT",
          discountType: "PERCENT",
          discountValue: 25,
          appliesTo: "SUBSCRIPTION",
        })
      );
    });
  });

  it("re-translates the success banner when the admin switches language", async () => {
    const listed = await vi.mocked(listAdminPromos).getMockImplementation()!();
    vi.mocked(updateAdminPromo).mockResolvedValue({ ...listed.items[0], isActive: false });

    render(
      <I18nProvider>
        <AdminPromosPage />
      </I18nProvider>
    );

    await screen.findByText("WELCOME50");
    fireEvent.click(screen.getByRole("button", { name: "Deactivate" }));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Pause promo" },
    });
    // Confirm while the UI is in Vietnamese, then switch back to English below.
    act(() => setCurrentLocale("vi"));
    fireEvent.click(screen.getByRole("button", { name: "Xác nhận thực hiện" }));

    expect(
      await screen.findByText("Đã cập nhật mã khuyến mãi thành công.")
    ).toBeInTheDocument();

    act(() => setCurrentLocale("en"));

    expect(screen.getByText("Promo code updated successfully.")).toBeInTheDocument();
    expect(screen.queryByText("Đã cập nhật mã khuyến mãi thành công.")).not.toBeInTheDocument();
  });
});
