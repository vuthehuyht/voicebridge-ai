"use client";

import React, { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { Download, Loader2, Lock, RotateCw } from "lucide-react";
import {
  LanguageDistributionChart,
  ListenerTimelineChart,
} from "@/components/rooms/analytics-charts";
import { apiErrorMessage } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import {
  type RoomAnalyticsResponse,
  downloadRoomAnalytics,
  getRoomAnalytics,
} from "@/lib/room-api";
import { formatSessionElapsed } from "@/lib/transcript-time";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";

interface SessionAnalyticsPanelProps {
  roomId: string;
  roomCode?: string | null;
}

/** SCR-05 Tab 3: Session Analytics, tier-gated CSV/PDF exports, and per-second credit breakdown. */
export function SessionAnalyticsPanel({ roomId, roomCode }: SessionAnalyticsPanelProps) {
  const t = useDomainTranslator(roomsMessages);
  const [data, setData] = useState<RoomAnalyticsResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState<unknown | null>(null);
  const [exportingFormat, setExportingFormat] = useState<"csv" | "pdf" | null>(null);
  const [exportError, setExportError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  const reload = useCallback(() => setReloadNonce((n) => n + 1), []);

  useEffect(() => {
    let cancelled = false;
    setData(null);
    setIsLoading(true);
    setLoadError(null);
    getRoomAnalytics(roomId)
      .then((res) => {
        if (!cancelled) {
          setData(res);
        }
      })
      .catch((error: unknown) => {
        if (!cancelled) {
          setLoadError(error);
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [roomId, reloadNonce]);

  const handleExport = async (format: "csv" | "pdf") => {
    setExportingFormat(format);
    setExportError(null);
    try {
      const blob = await downloadRoomAnalytics(roomId, format);
      const slug = (roomCode || roomId).replace(/[^A-Za-z0-9._-]/g, "_");
      saveBlobAs(blob, `session-analytics-${slug}.${format}`);
    } catch (error) {
      setExportError(apiErrorMessage(error, t("analytics.exportError")));
    } finally {
      setExportingFormat(null);
    }
  };

  if (isLoading && !data) {
    return (
      <div className="flex items-center gap-2 rounded-xl border border-border bg-card p-6 text-sm text-muted-foreground">
        <Loader2 className="h-4 w-4 animate-spin" />
        <span>{t("analytics.loading")}</span>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="space-y-3 rounded-xl border border-destructive/30 bg-destructive/5 p-5">
        <p role="alert" className="text-xs font-medium text-destructive">
          {loadError ? apiErrorMessage(loadError, t("analytics.loadError")) : t("analytics.loadError")}
        </p>
        <button
          type="button"
          onClick={reload}
          className="inline-flex h-8 items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted"
        >
          <RotateCw className="h-3.5 w-3.5" />
          <span>{t("analytics.retry")}</span>
        </button>
      </div>
    );
  }

  const cb = data.creditBreakdown;
  const kpiCards = [
    { label: t("analytics.kpiPeak"), value: String(data.peakListeners) },
    { label: t("analytics.kpiAvg"), value: data.avgListeners.toFixed(1) },
    {
      label: t("analytics.kpiDuration"),
      value: formatSessionElapsed(data.totalDurationSec * 1000) ?? "00:00",
    },
    {
      label: t("analytics.kpiCredits"),
      value: formatCredits(parseDecimalNumber(cb.totalCredits, 0)),
    },
  ];

  const isTimeBasedOnly =
    parseDecimalNumber(cb.totalCredits, 0) > 0 &&
    parseDecimalNumber(cb.mtCredits, 0) === 0 &&
    parseDecimalNumber(cb.ttsCredits, 0) === 0 &&
    parseDecimalNumber(cb.listenerCredits, 0) === 0;

  const creditCells = isTimeBasedOnly
    ? [
        {
          label: t("analytics.creditSessionTime"),
          credits: cb.totalCredits,
          note: t("analytics.creditSessionTimeNote"),
        },
      ]
    : [
        { label: t("analytics.creditStt"), credits: cb.sttCredits },
        { label: t("analytics.creditMt"), credits: cb.mtCredits },
        { label: t("analytics.creditTts"), credits: cb.ttsCredits },
        { label: t("analytics.creditListeners"), credits: cb.listenerCredits },
      ];

  const bucketItems = [
    { label: t("analytics.bucketPromo"), value: cb.bucketBreakdown.promo ?? "0.00" },
    { label: t("analytics.bucketPlan"), value: cb.bucketBreakdown.plan ?? "0.00" },
    { label: t("analytics.bucketTopup"), value: cb.bucketBreakdown.topup ?? "0.00" },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-end gap-2">
        {data.canExportCsv ? (
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void handleExport("csv")}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            {exportingFormat === "csv" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>{t("analytics.exportCsv")}</span>
          </button>
        ) : (
          <Link
            href="/dashboard/billing"
            title={t("analytics.exportLockedHint")}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <Lock className="h-3.5 w-3.5" />
            <span>{t("analytics.exportCsv")}</span>
          </Link>
        )}

        {data.canExportPdf ? (
          <button
            type="button"
            disabled={exportingFormat !== null}
            onClick={() => void handleExport("pdf")}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {exportingFormat === "pdf" ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>{t("analytics.exportPdf")}</span>
          </button>
        ) : (
          <Link
            href="/dashboard/billing"
            title={t("analytics.exportLockedHint")}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-muted/40 px-3 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <Lock className="h-3.5 w-3.5" />
            <span>{t("analytics.exportPdf")}</span>
          </Link>
        )}
      </div>

      {exportError && (
        <p
          role="alert"
          className="rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
        >
          {exportError}
        </p>
      )}

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {kpiCards.map((card) => (
          <div key={card.label} className="rounded-xl border border-border bg-card p-3.5">
            <p className="text-[11px] font-medium text-muted-foreground">{card.label}</p>
            <p className="mt-1 text-lg font-bold tabular-nums text-foreground">{card.value}</p>
          </div>
        ))}
      </div>

      {data.hasDetailedAnalytics ? (
        <div className="grid gap-4 lg:grid-cols-2">
          <ListenerTimelineChart timeline={data.timeline} peakListeners={data.peakListeners} />
          <LanguageDistributionChart items={data.languageDistribution} />
        </div>
      ) : (
        <div className="flex flex-col gap-3 rounded-xl border border-indigo-200 bg-indigo-50/60 p-4 sm:flex-row sm:items-center sm:justify-between">
          <div className="space-y-1">
            <h3 className="text-sm font-bold text-foreground">{t("analytics.upgradeTitle")}</h3>
            <p className="text-xs text-muted-foreground">{t("analytics.upgradeDesc")}</p>
          </div>
          <Link
            href="/dashboard/billing"
            className="inline-flex h-9 shrink-0 items-center justify-center rounded-lg bg-indigo-600 px-3.5 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            {t("analytics.upgradeButton")}
          </Link>
        </div>
      )}

      <section className="space-y-3 rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-bold text-foreground">{t("analytics.creditsTitle")}</h3>
        <div
          className={
            isTimeBasedOnly
              ? "grid grid-cols-1 gap-3"
              : "grid grid-cols-2 gap-3 sm:grid-cols-4"
          }
        >
          {creditCells.map((cell) => (
            <div key={cell.label} className="rounded-lg border border-border p-3 text-xs">
              <p className="text-muted-foreground">{cell.label}</p>
              <p className="mt-1 font-bold tabular-nums text-foreground">
                {formatCredits(parseDecimalNumber(cell.credits, 0))}
              </p>
              {"note" in cell && cell.note && (
                <p className="mt-1 text-[11px] text-muted-foreground">{cell.note}</p>
              )}
            </div>
          ))}
        </div>

        <div className="rounded-lg border border-border bg-muted/30 p-3">
          <p className="text-[11px] font-semibold text-muted-foreground">
            {t("analytics.bucketsTitle")}
          </p>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs">
            {bucketItems.map((bucket) => (
              <div key={bucket.label} className="flex items-center gap-1.5">
                <span className="text-muted-foreground">{bucket.label}:</span>
                <span className="font-semibold tabular-nums text-foreground">
                  {formatCredits(parseDecimalNumber(bucket.value, 0))}
                </span>
              </div>
            ))}
          </div>
        </div>

        <div>
          <h4 className="text-xs font-semibold text-muted-foreground">
            {t("analytics.intervalsTitle")}
          </h4>
          {data.intervals.length === 0 ? (
            <p className="mt-2 text-xs text-muted-foreground">{t("analytics.intervalsEmpty")}</p>
          ) : (
            <div className="mt-2 max-h-64 overflow-y-auto rounded-lg border border-border">
              <table className="w-full text-left text-[11px]">
                <thead className="sticky top-0 bg-muted text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2">#</th>
                    <th className="px-3 py-2">{t("analytics.colDuration")}</th>
                    <th className="px-3 py-2">{t("analytics.colListenerSec")}</th>
                    <th className="px-3 py-2">{t("analytics.colChars")}</th>
                    <th className="px-3 py-2 text-right">{t("analytics.colDeducted")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {data.intervals.map((iv) => (
                    <tr key={iv.intervalIndex}>
                      <td className="px-3 py-1.5 font-mono">{iv.intervalIndex}</td>
                      <td className="px-3 py-1.5 tabular-nums">{iv.durationSeconds}</td>
                      <td className="px-3 py-1.5 tabular-nums">{iv.listenerSeconds}</td>
                      <td className="px-3 py-1.5 tabular-nums">
                        {iv.mtCharacterCount} / {iv.ttsCharacterCount}
                      </td>
                      <td className="px-3 py-1.5 text-right font-semibold tabular-nums">
                        {formatCredits(parseDecimalNumber(iv.creditsDeducted, 0))}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </section>
    </div>
  );
}
