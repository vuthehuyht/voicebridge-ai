import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import PricingCreditsProductPage from "./page";
import { DEFAULT_FREE_ENTITLEMENTS } from "@/lib/plan-api";

vi.mock("next/navigation", () => ({
  usePathname: () => "/pricing",
}));

describe("PricingCreditsProductPage (/pricing)", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("hydrates plan cards, burn-rate label, and comparison matrix from GET /api/v1/plans", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          plans: [
            {
              code: "PRO",
              name: "Pro Live",
              priceUsd: "25.00",
              monthlyCredits: "2400.00",
              topupBonusPct: 8,
              entitlements: {
                ...DEFAULT_FREE_ENTITLEMENTS,
                allowedRoomModes: ["1_ON_1", "BROADCAST"],
                maxTargetLangs: 4,
                maxListeners: 150,
                maxRoomDurationMinutes: null,
                allowTts: true,
              },
              sortOrder: 2,
            },
            {
              code: "FREE",
              name: "Free",
              priceUsd: "0.00",
              monthlyCredits: "0.00",
              topupBonusPct: 0,
              entitlements: DEFAULT_FREE_ENTITLEMENTS,
              sortOrder: 1,
            },
          ],
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    render(<PricingCreditsProductPage />);

    await waitFor(() => {
      expect(screen.getByText("Pro Live")).toBeInTheDocument();
    });
    expect(screen.getByText("$25/tháng")).toBeInTheDocument();
    expect(screen.getByText("2.400 Cr / tháng")).toBeInTheDocument();
    expect(screen.getByText(/Bonus nạp lẻ: \+8%/i)).toBeInTheDocument();
    // Burn Rate simulator label and comparison table header stay synced with API data
    expect(screen.getByText(/Thời lượng với gói Pro Live \(2\.400 Cr\)/i)).toBeInTheDocument();
    expect(
      screen.getByRole("columnheader", { name: "Pro Live ($25)" })
    ).toBeInTheDocument();
  });

  it("falls back gracefully to static plan catalog when API fails", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("Offline"));

    render(<PricingCreditsProductPage />);

    expect(await screen.findByText("$19/tháng")).toBeInTheDocument();
    expect(screen.getByText("1.800 Cr / tháng")).toBeInTheDocument();
    expect(screen.getByText(/Thời lượng với gói PRO \(1\.800 Cr\)/i)).toBeInTheDocument();
  });

  it("renders English pricing heading and simulator when locale is set to en", async () => {
    setCurrentLocale("en");
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new Error("Offline"));

    render(
      <I18nProvider>
        <PricingCreditsProductPage />
      </I18nProvider>
    );

    expect(
      await screen.findByRole("heading", {
        name: "Transparent pricing, billed accurately per second",
      })
    ).toBeInTheDocument();
    expect(screen.getByText("Credit Burn Rate Simulator")).toBeInTheDocument();
  });
});
