import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  getAdminPricing,
  listAdminCreditPacks,
  listAdminPlans,
  updateAdminCreditPack,
  updateAdminPlan,
  updateAdminPricing,
} from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminPlansPricingPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  listAdminPlans: vi.fn(),
  updateAdminPlan: vi.fn(),
  listAdminCreditPacks: vi.fn(),
  updateAdminCreditPack: vi.fn(),
  getAdminPricing: vi.fn(),
  updateAdminPricing: vi.fn(),
}));

describe("AdminPlansPricingPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(listAdminPlans).mockResolvedValue({
      items: [
        {
          id: "p1",
          code: "PRO",
          name: "Pro",
          priceUsd: 19,
          monthlyCredits: 1800,
          topupBonusPct: 5,
          entitlements: { maxListeners: 100 },
          stripePriceId: null,
          isActive: true,
          sortOrder: 2,
          updatedAt: "2026-12-10T00:00:00Z",
        },
      ],
    });
    vi.mocked(listAdminCreditPacks).mockResolvedValue({
      items: [
        {
          id: "pk1",
          code: "PACK_S",
          name: "Pack S",
          priceUsd: 10,
          baseCredits: 1000,
          stripePriceId: null,
          isActive: true,
          sortOrder: 1,
          updatedAt: "2026-12-10T00:00:00Z",
        },
      ],
    });
    vi.mocked(getAdminPricing).mockResolvedValue({
      active: {
        id: "cfg-1",
        version: 1,
        isActive: true,
        baseCreditsPerMin: 5.0,
        extraLangCreditsPerMin: 2.0,
        sttCreditsPerMin: 5.5,
        mtCreditsPer1kChars: 3.5,
        ttsCreditsPer1kChars: 4.0,
        listenerCreditsPer100Min: 0.5,
        aiSummaryProCredits: 15,
        aiSummaryBusinessCredits: 25,
        sttCogsUsdPerMin: 0.024,
        mtCogsUsdPer1kChars: 0.015,
        ttsCogsUsdPer1kChars: 0.016,
        fanoutCogsUsdPer100Min: 0.002,
        usdToVndRate: 25500,
        effectiveFrom: "2026-12-01T00:00:00Z",
        createdBy: "adm-1",
        reason: "Initial seed",
        createdAt: "2026-12-01T00:00:00Z",
      },
      history: [],
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("edits plan, switches to credit packs and dynamic pricing tabs, and publishes new version", async () => {
    vi.mocked(updateAdminPlan).mockResolvedValue({
      id: "p1",
      code: "PRO",
      name: "Pro Plus",
      priceUsd: 22,
      monthlyCredits: 2000,
      topupBonusPct: 10,
      entitlements: { maxListeners: 100 },
      stripePriceId: null,
      isActive: true,
      sortOrder: 2,
      updatedAt: "2026-12-11T00:00:00Z",
    });
    vi.mocked(updateAdminCreditPack).mockResolvedValue({
      id: "pk1",
      code: "PACK_S",
      name: "Starter",
      priceUsd: 12,
      baseCredits: 1200,
      stripePriceId: null,
      isActive: true,
      sortOrder: 1,
      updatedAt: "2026-12-11T00:00:00Z",
    });
    vi.mocked(updateAdminPricing).mockResolvedValue({
      active: {
        id: "cfg-2",
        version: 2,
        isActive: true,
        baseCreditsPerMin: 5.0,
        extraLangCreditsPerMin: 2.0,
        sttCreditsPerMin: 5.5,
        mtCreditsPer1kChars: 3.5,
        ttsCreditsPer1kChars: 4.0,
        listenerCreditsPer100Min: 0.5,
        aiSummaryProCredits: 15,
        aiSummaryBusinessCredits: 25,
        sttCogsUsdPerMin: 0.024,
        mtCogsUsdPer1kChars: 0.015,
        ttsCogsUsdPer1kChars: 0.016,
        fanoutCogsUsdPer100Min: 0.002,
        usdToVndRate: 26000,
        effectiveFrom: "2026-12-11T00:00:00Z",
        createdBy: "adm-1",
        reason: "FX adjust",
        createdAt: "2026-12-11T00:00:00Z",
      },
      history: [],
    });

    render(
      <I18nProvider>
        <AdminPlansPricingPage />
      </I18nProvider>
    );

    expect(await screen.findByText("PRO")).toBeInTheDocument();

    // Edit plan
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Update Pro plan" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Plan" }));
    await waitFor(() => {
      expect(updateAdminPlan).toHaveBeenCalled();
    });

    // Credit Packs tab
    fireEvent.click(screen.getByRole("button", { name: "Credit Packs" }));
    expect(screen.getByText("PACK_S")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Edit" }));
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Update Pack S" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Save Pack" }));
    await waitFor(() => {
      expect(updateAdminCreditPack).toHaveBeenCalled();
    });

    // Dynamic Pricing tab: validates empty >= 0 field and out-of-range VND rate before API call, then submits all fields
    fireEvent.click(screen.getByRole("button", { name: "Dynamic Pricing & FX" }));
    fireEvent.change(screen.getByLabelText("Listeners Cr / 100 min"), { target: { value: "" } });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "Empty field check" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publish New Version" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/1,000 and 1,000,000/i);
    expect(updateAdminPricing).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Listeners Cr / 100 min"), { target: { value: "0.5" } });
    fireEvent.change(screen.getByLabelText("USD -> VND Rate"), { target: { value: "500" } });
    fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
      target: { value: "FX adjust" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publish New Version" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/1,000 and 1,000,000/i);
    expect(updateAdminPricing).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("USD -> VND Rate"), { target: { value: "26000" } });
    fireEvent.change(screen.getByLabelText("Base 1-lang rate (Cr / min)"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Publish New Version" }));
    expect(screen.getByRole("alert")).toHaveTextContent(/1,000 and 1,000,000/i);
    expect(updateAdminPricing).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText("Base 1-lang rate (Cr / min)"), {
      target: { value: "6" },
    });
    fireEvent.change(screen.getByLabelText("Extra lang rate (Cr / min)"), {
      target: { value: "2.5" },
    });
    fireEvent.change(screen.getByLabelText("Listeners Cr / 100 min"), { target: { value: "0.75" } });
    fireEvent.change(screen.getByLabelText("AI Summary Pro (Cr)"), { target: { value: "18" } });
    fireEvent.click(screen.getByRole("button", { name: "Publish New Version" }));

    await waitFor(() => {
      expect(updateAdminPricing).toHaveBeenCalledWith(
        expect.objectContaining({
          baseCreditsPerMin: 6,
          extraLangCreditsPerMin: 2.5,
          listenerCreditsPer100Min: 0.75,
          aiSummaryProCredits: 18,
          usdToVndRate: 26000,
          reason: "FX adjust",
        })
      );
    });
  });
});
