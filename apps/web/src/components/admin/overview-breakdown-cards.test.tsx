import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { AdminOverviewResponse } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { OverviewBreakdownCards, formatUsd } from "./overview-breakdown-cards";

const sampleOverview: AdminOverviewResponse = {
  period: "month",
  startDate: "2026-11-10T00:00:00Z",
  endDate: "2026-12-10T00:00:00Z",
  revenue: {
    totalUsd: 100,
    subscriptionUsd: 59,
    topupUsd: 50,
    refundUsd: 9,
    byProvider: { stripeUsd: 70, vietqrUsd: 30 },
    transactionCount: 4,
  },
  credits: {
    granted: 5000,
    consumed: 1200,
    expired: 200,
    netDelta: 3600,
  },
  cogs: {
    sttUsd: 10,
    mtUsd: 5,
    ttsUsd: 4,
    fanoutUsd: 1,
    summaryUsd: 2,
    totalUsd: 22,
  },
  margin: {
    grossProfitUsd: 78,
    grossMarginPct: 78,
    warningThresholdPct: 55,
    isLowMarginAlert: false,
  },
  operations: {
    activeRoomsCount: 3,
    totalListenersOnline: 45,
    dau: 12,
    mau: 50,
    totalActiveHosts: 120,
  },
};

describe("OverviewBreakdownCards", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders revenue provider split, AI COGS breakdown, and credit economy", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <OverviewBreakdownCards overview={sampleOverview} />
      </I18nProvider>
    );

    expect(screen.getByText("Revenue by Provider & Type")).toBeInTheDocument();
    expect(screen.getByText("$70.00")).toBeInTheDocument();
    expect(screen.getByText("$30.00")).toBeInTheDocument();
    expect(screen.getByText("-$9.00")).toBeInTheDocument();

    expect(screen.getByText("AI COGS Breakdown")).toBeInTheDocument();
    expect(screen.getByText("$10.0000")).toBeInTheDocument();
    expect(screen.getByText("$2.0000")).toBeInTheDocument();

    expect(screen.getByText("Credit Economy")).toBeInTheDocument();
    expect(screen.getByText("+5,000.00 Cr")).toBeInTheDocument();
    expect(screen.getByText("-1,200.00 Cr")).toBeInTheDocument();
    expect(screen.getByText("-200.00 Cr")).toBeInTheDocument();
    expect(screen.getByText("+3,600.00 Cr")).toBeInTheDocument();
  });

  it("formats negative USD, negative granted credits, and zero refunds cleanly", () => {
    setCurrentLocale("en");
    expect(formatUsd(-15.5)).toBe("-$15.50");

    render(
      <I18nProvider>
        <OverviewBreakdownCards
          overview={{
            ...sampleOverview,
            revenue: { ...sampleOverview.revenue, refundUsd: 0 },
            credits: { ...sampleOverview.credits, granted: -100 },
          }}
        />
      </I18nProvider>
    );

    expect(screen.getByText("$0.00")).toBeInTheDocument();
    expect(screen.getByText("-100.00 Cr")).toBeInTheDocument();
    expect(screen.queryByText("+-100.00 Cr")).not.toBeInTheDocument();
    expect(screen.queryByText("-$0.00")).not.toBeInTheDocument();
  });
});
