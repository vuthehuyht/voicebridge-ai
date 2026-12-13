"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  Activity,
  AlertTriangle,
  Cpu,
  DollarSign,
  RefreshCw,
  TrendingUp,
} from "lucide-react";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import {
  OverviewBreakdownCards,
  formatUsd,
} from "@/components/admin/overview-breakdown-cards";
import {
  type AdminOverviewParams,
  type AdminOverviewResponse,
  type AdminPeriod,
  getAdminOverview,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";
import { cn } from "@/lib/utils";

const PRESET_PERIODS: Exclude<AdminPeriod, "custom">[] = ["day", "week", "month"];
const MAX_CUSTOM_RANGE_MS = 366 * 86_400_000;

function parseCustomDateRange(
  startInput: string,
  endInput: string
): { startDate: string; endDate: string } | null {
  if (!startInput || !endInput) {
    return null;
  }
  const startIso = new Date(`${startInput}T00:00:00.000Z`);
  const endIso = new Date(`${endInput}T23:59:59.999Z`);
  const startMs = startIso.getTime();
  const endMs = endIso.getTime();
  if (
    Number.isNaN(startMs) ||
    Number.isNaN(endMs) ||
    startMs >= endMs ||
    endMs - startMs > MAX_CUSTOM_RANGE_MS
  ) {
    return null;
  }
  return { startDate: startIso.toISOString(), endDate: endIso.toISOString() };
}

export default function AdminOverviewPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [period, setPeriod] = useState<AdminPeriod>("month");
  const [startDateInput, setStartDateInput] = useState("");
  const [endDateInput, setEndDateInput] = useState("");
  const [rangeError, setRangeError] = useLocalizedMessage();
  const [overview, setOverview] = useState<AdminOverviewResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useLocalizedMessage();

  useEffect(() => {
    return () => {
      requestIdRef.current += 1;
    };
  }, []);

  const loadOverview = useCallback(async (params: AdminOverviewParams) => {
    const reqId = ++requestIdRef.current;
    setIsLoading(true);
    setLoadError(null);
    try {
      const data = await getAdminOverview(params);
      if (reqId === requestIdRef.current) {
        setOverview(data);
      }
    } catch (err) {
      if (reqId === requestIdRef.current) {
        setLoadError(adminApiError(err, "overview.loadingError"));
      }
    } finally {
      if (reqId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [setLoadError]);

  useEffect(() => {
    if (period === "custom") {
      return;
    }
    void loadOverview({ period });
  }, [period, loadOverview]);

  const handleSelectPeriod = (nextPeriod: AdminPeriod) => {
    setRangeError(null);
    setPeriod(nextPeriod);
  };

  const runCustomOverview = () => {
    const parsed = parseCustomDateRange(startDateInput, endDateInput);
    if (!parsed) {
      setRangeError(adminText("period.invalidRange"));
      return;
    }
    setRangeError(null);
    void loadOverview({
      period: "custom",
      startDate: parsed.startDate,
      endDate: parsed.endDate,
    });
  };

  const handleApplyCustom = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    runCustomOverview();
  };

  const handleRefresh = () => {
    if (period === "custom") {
      runCustomOverview();
      return;
    }
    void loadOverview({ period });
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-xl font-bold text-slate-900">
            {t("overview.title")}
          </h1>
          <p className="mt-1 text-xs text-muted-foreground">
            {t("overview.subtitle")}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            role="group"
            aria-label={t("overview.windowLabel")}
            className="inline-flex rounded-xl border border-border bg-slate-50 p-1"
          >
            {PRESET_PERIODS.map((preset) => (
              <button
                key={preset}
                type="button"
                onClick={() => handleSelectPeriod(preset)}
                className={cn(
                  "rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                  period === preset
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-muted-foreground hover:text-foreground"
                )}
              >
                {t(`period.${preset}`)}
              </button>
            ))}
            <button
              type="button"
              onClick={() => handleSelectPeriod("custom")}
              className={cn(
                "rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors",
                period === "custom"
                  ? "bg-white text-slate-900 shadow-xs"
                  : "text-muted-foreground hover:text-foreground"
              )}
            >
              {t("period.custom")}
            </button>
          </div>

          <button
            type="button"
            onClick={handleRefresh}
            disabled={isLoading}
            className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-muted disabled:opacity-60"
          >
            <RefreshCw className={cn("h-3.5 w-3.5", isLoading && "animate-spin")} />
            <span>{isLoading ? t("overview.refreshing") : t("overview.refresh")}</span>
          </button>
        </div>
      </div>

      {period === "custom" && (
        <form
          onSubmit={handleApplyCustom}
          className="flex flex-wrap items-end gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs"
        >
          <div>
            <label
              htmlFor="admin-start-date"
              className="block text-xs font-semibold text-slate-700"
            >
              {t("period.startLabel")}
            </label>
            <input
              id="admin-start-date"
              type="date"
              value={startDateInput}
              onChange={(e) => setStartDateInput(e.target.value)}
              className="mt-1 rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground"
            />
          </div>
          <div>
            <label
              htmlFor="admin-end-date"
              className="block text-xs font-semibold text-slate-700"
            >
              {t("period.endLabel")}
            </label>
            <input
              id="admin-end-date"
              type="date"
              value={endDateInput}
              onChange={(e) => setEndDateInput(e.target.value)}
              className="mt-1 rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground"
            />
          </div>
          <button
            type="submit"
            disabled={isLoading}
            className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
          >
            {t("period.apply")}
          </button>
          {rangeError && (
            <p role="alert" className="w-full text-xs font-medium text-destructive">
              {rangeError}
            </p>
          )}
        </form>
      )}

      {loadError && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span className="font-medium">{loadError}</span>
          <button
            type="button"
            onClick={handleRefresh}
            className="shrink-0 rounded-lg border border-destructive/30 bg-white px-3 py-1 font-semibold text-destructive hover:bg-destructive/5"
          >
            {tc("actions.retry")}
          </button>
        </div>
      )}

      {isLoading && !overview && (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
          {Array.from({ length: 4 }).map((_, index) => (
            <div
              key={index}
              className="h-32 animate-pulse rounded-2xl border border-border bg-white p-5"
            />
          ))}
        </div>
      )}

      {overview && (
        <>
          {overview.margin.isLowMarginAlert && (
            <div
              role="alert"
              className="flex items-start gap-3 rounded-2xl border border-rose-300 bg-rose-50 px-4 py-3.5 text-rose-900"
            >
              <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0 text-rose-600" />
              <div className="text-xs">
                <p className="font-bold">
                  {t("margin.alertTitle", {
                    threshold: overview.margin.warningThresholdPct,
                  })}
                </p>
                <p className="mt-0.5 text-rose-800">
                  {overview.margin.grossMarginPct === null
                    ? t("margin.alertZeroRevenue", {
                        cogs: formatUsd(overview.cogs.totalUsd),
                      })
                    : t("margin.alertDesc", {
                        pct: overview.margin.grossMarginPct.toFixed(2),
                        profit: formatUsd(overview.margin.grossProfitUsd),
                        threshold: overview.margin.warningThresholdPct,
                      })}
                </p>
              </div>
            </div>
          )}

          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <article className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-muted-foreground">
                  {t("kpi.revenueTitle")}
                </span>
                <DollarSign className="h-4 w-4 text-emerald-600" />
              </div>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {formatUsd(overview.revenue.totalUsd)}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {t("kpi.revenueSub", { count: overview.revenue.transactionCount })}
              </p>
            </article>

            <article className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-muted-foreground">
                  {t("kpi.cogsTitle")}
                </span>
                <Cpu className="h-4 w-4 text-sky-600" />
              </div>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {formatUsd(overview.cogs.totalUsd)}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {t("kpi.cogsSub")}
              </p>
            </article>

            <article
              className={cn(
                "rounded-2xl border bg-white p-5 shadow-xs",
                overview.margin.isLowMarginAlert
                  ? "border-rose-300"
                  : "border-border"
              )}
            >
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-muted-foreground">
                  {t("kpi.marginTitle")}
                </span>
                <TrendingUp
                  className={cn(
                    "h-4 w-4",
                    overview.margin.isLowMarginAlert
                      ? "text-rose-600"
                      : "text-indigo-600"
                  )}
                />
              </div>
              <p
                className={cn(
                  "mt-2 text-2xl font-bold",
                  overview.margin.isLowMarginAlert
                    ? "text-rose-700"
                    : "text-slate-900"
                )}
              >
                {overview.margin.grossMarginPct === null
                  ? "—"
                  : `${overview.margin.grossMarginPct.toFixed(2)}%`}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {overview.margin.grossMarginPct === null
                  ? t("kpi.marginNoRevenue", {
                      threshold: overview.margin.warningThresholdPct,
                    })
                  : t("kpi.marginSub", {
                      profit: formatUsd(overview.margin.grossProfitUsd),
                      threshold: overview.margin.warningThresholdPct,
                    })}
              </p>
            </article>

            <article className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-muted-foreground">
                  {t("kpi.opsTitle")}
                </span>
                <Activity className="h-4 w-4 text-amber-600" />
              </div>
              <p className="mt-2 text-2xl font-bold text-slate-900">
                {overview.operations.activeRoomsCount}
              </p>
              <p className="mt-1 text-xs text-muted-foreground">
                {t("kpi.opsListeners", {
                  count:
                    overview.operations.totalListenersOnline === null
                      ? "—"
                      : overview.operations.totalListenersOnline,
                })}
              </p>
              <p className="mt-0.5 text-[11px] text-muted-foreground">
                {t("kpi.opsDauMau", {
                  dau: overview.operations.dau,
                  mau: overview.operations.mau,
                })}{" "}
                ·{" "}
                {t("kpi.opsActiveHosts", {
                  count: overview.operations.totalActiveHosts,
                })}
              </p>
            </article>
          </div>

          <OverviewBreakdownCards overview={overview} />
        </>
      )}
    </div>
  );
}
