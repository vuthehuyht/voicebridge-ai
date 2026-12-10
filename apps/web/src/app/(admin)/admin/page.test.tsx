import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { type AdminOverviewResponse, getAdminOverview } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminOverviewPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  getAdminOverview: vi.fn(),
}));

const mockedGetAdminOverview = vi.mocked(getAdminOverview);

function buildOverview(overrides: Partial<AdminOverviewResponse> = {}): AdminOverviewResponse {
  return {
    period: "month",
    startDate: "2026-11-10T00:00:00Z",
    endDate: "2026-12-10T00:00:00Z",
    revenue: {
      totalUsd: 100,
      subscriptionUsd: 59,
      topupUsd: 41,
      refundUsd: 0,
      byProvider: { stripeUsd: 70, vietqrUsd: 30 },
      transactionCount: 2,
    },
    credits: {
      granted: 3000,
      consumed: 500,
      expired: 50,
      netDelta: 2450,
    },
    cogs: {
      sttUsd: 10,
      mtUsd: 5,
      ttsUsd: 4,
      fanoutUsd: 1,
      summaryUsd: 0,
      totalUsd: 20,
    },
    margin: {
      grossProfitUsd: 80,
      grossMarginPct: 80,
      warningThresholdPct: 55,
      isLowMarginAlert: false,
    },
    operations: {
      activeRoomsCount: 4,
      totalListenersOnline: 22,
      dau: 10,
      mau: 35,
      totalActiveHosts: 90,
    },
    ...overrides,
  };
}

describe("AdminOverviewPage (/admin)", () => {
  beforeEach(() => {
    vi.resetAllMocks();
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("loads default month overview and switches preset and custom periods", async () => {
    mockedGetAdminOverview
      .mockResolvedValueOnce(buildOverview())
      .mockResolvedValueOnce(buildOverview({ period: "week" }))
      .mockResolvedValueOnce(buildOverview({ period: "custom" }));

    render(
      <I18nProvider>
        <AdminOverviewPage />
      </I18nProvider>
    );

    expect(await screen.findByText("$100.00")).toBeInTheDocument();
    expect(screen.getByText("80.00%")).toBeInTheDocument();
    expect(screen.getByText("22 online listeners")).toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(mockedGetAdminOverview).toHaveBeenCalledWith({ period: "month" });

    fireEvent.click(screen.getByRole("button", { name: "7 days" }));
    await waitFor(() => {
      expect(mockedGetAdminOverview).toHaveBeenCalledWith({ period: "week" });
    });

    fireEvent.click(screen.getByRole("button", { name: "Custom" }));
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please select a valid start and end date (maximum 366 days)."
    );

    fireEvent.change(screen.getByLabelText("Start date"), { target: { value: "2026-12-01" } });
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2026-12-10" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));

    await waitFor(() => {
      expect(mockedGetAdminOverview).toHaveBeenCalledWith({
        period: "custom",
        startDate: "2026-12-01T00:00:00.000Z",
        endDate: "2026-12-10T23:59:59.999Z",
      });
    });
  });

  it("shows low gross margin alert banner when isLowMarginAlert is true and handles errors", async () => {
    mockedGetAdminOverview
      .mockResolvedValueOnce(
        buildOverview({
          margin: {
            grossProfitUsd: 40,
            grossMarginPct: 40,
            warningThresholdPct: 55,
            isLowMarginAlert: true,
          },
        })
      )
      .mockRejectedValueOnce(new Error("Network failure"));

    render(
      <I18nProvider>
        <AdminOverviewPage />
      </I18nProvider>
    );

    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("Low Gross Margin Alert (< 55%)");
    expect(alert).toHaveTextContent("40.00%");

    fireEvent.click(screen.getByRole("button", { name: "Refresh" }));
    expect(
      await screen.findByText("Unable to load admin overview metrics.")
    ).toBeInTheDocument();
  });

  it("rejects custom range > 366 days and ignores stale out-of-order responses", async () => {
    let resolveSlow!: (value: AdminOverviewResponse) => void;
    const slowPromise = new Promise<AdminOverviewResponse>((resolve) => {
      resolveSlow = resolve;
    });
    mockedGetAdminOverview
      .mockReturnValueOnce(slowPromise)
      .mockResolvedValueOnce(buildOverview({ period: "day", revenue: { ...buildOverview().revenue, totalUsd: 250 } }));

    render(
      <I18nProvider>
        <AdminOverviewPage />
      </I18nProvider>
    );

    // Switch quickly from default month to 24 hours before month resolves.
    fireEvent.click(screen.getByRole("button", { name: "24 hours" }));
    expect(await screen.findByText("$250.00")).toBeInTheDocument();

    // Now resolve the stale month response with $999 -> must NOT overwrite $250.00.
    resolveSlow(
      buildOverview({
        period: "month",
        revenue: { ...buildOverview().revenue, totalUsd: 999 },
      })
    );
    await waitFor(() => {
      expect(screen.getByText("$250.00")).toBeInTheDocument();
    });
    expect(screen.queryByText("$999.00")).not.toBeInTheDocument();

    // Reject custom range > 366 days.
    fireEvent.click(screen.getByRole("button", { name: "Custom" }));
    fireEvent.change(screen.getByLabelText("Start date"), { target: { value: "2025-01-01" } });
    fireEvent.change(screen.getByLabelText("End date"), { target: { value: "2026-12-10" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Please select a valid start and end date (maximum 366 days)."
    );
  });
});
