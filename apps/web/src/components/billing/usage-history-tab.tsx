"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { cn, formatCredits, formatDateTime, parseDecimalNumber } from "@/lib/utils";
import {
  type SessionBreakdownResponse,
  type UsageHistoryItem,
  getSessionBreakdown,
  listUsageHistory,
} from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";
import { SessionBreakdownModal } from "./session-breakdown-modal";

interface UsageHistoryTabProps {
  /** Bumped by the page's Retry button to refetch. */
  reloadNonce: number;
  feedback: BillingFeedback;
}

export function UsageHistoryTab({ reloadNonce, feedback }: UsageHistoryTabProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const [items, setItems] = useState<UsageHistoryItem[]>([]);
  const [filterEvent, setFilterEvent] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [breakdown, setBreakdown] = useState<SessionBreakdownResponse | null>(null);
  const [isLoadingBreakdown, setIsLoadingBreakdown] = useState(false);
  const { showError } = feedback;

  useEffect(() => {
    let cancelled = false;
    const fetchUsage = async () => {
      setIsLoading(true);
      try {
        const res = await listUsageHistory({
          eventType: filterEvent || undefined,
          page: 1,
          limit: 25,
        });
        if (!cancelled) {
          setItems(res.items);
        }
      } catch (err) {
        if (!cancelled) {
          showError(
            apiErrorMessage(
              err,
              translateFromDictionary(
                billingMessages,
                getCurrentLocale(),
                "usageHistory.loadError"
              )
            )
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };
    void fetchUsage();
    return () => {
      cancelled = true;
    };
  }, [filterEvent, reloadNonce, showError]);

  const closeBreakdown = useCallback(() => setBreakdown(null), []);

  const handleOpenBreakdown = async (roomId: string) => {
    setIsLoadingBreakdown(true);
    feedback.clearError();
    try {
      setBreakdown(await getSessionBreakdown(roomId));
    } catch (error) {
      feedback.showError(apiErrorMessage(error, t("usageHistory.breakdownError")));
    } finally {
      setIsLoadingBreakdown(false);
    }
  };

  return (
    <>
      <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-bold text-foreground">{t("usageHistory.title")}</h2>
            <p className="text-xs text-muted-foreground">{t("usageHistory.subtitle")}</p>
          </div>
          <select
            aria-label={t("usageHistory.filterAria")}
            value={filterEvent}
            onChange={(e) => setFilterEvent(e.target.value)}
            className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
          >
            <option value="">{t("usageHistory.filterAll")}</option>
            <option value="ROOM_USAGE">{t("usageHistory.eventRoomUsage")}</option>
            <option value="AI_SUMMARY">AI Summary</option>
            <option value="GRANT_PLAN">{t("usageHistory.eventGrantPlan")}</option>
            <option value="GRANT_TOPUP">{t("usageHistory.eventGrantTopup")}</option>
            <option value="GRANT_PROMO">{t("usageHistory.eventGrantPromo")}</option>
            <option value="CREDIT_EXPIRED">{t("usageHistory.eventExpired")}</option>
          </select>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
            <Loader2 className="mr-2 h-4 w-4 animate-spin" />
            {t("usageHistory.loading")}
          </div>
        ) : items.length === 0 ? (
          <p className="py-10 text-center text-xs text-muted-foreground">
            {t("usageHistory.empty")}
          </p>
        ) : (
          <div className="mt-4 overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-[11px] uppercase text-muted-foreground">
                <tr>
                  <th className="py-2.5 pr-4">{t("usageHistory.colTime")}</th>
                  <th className="py-2.5 pr-4">{t("usageHistory.colEvent")}</th>
                  <th className="py-2.5 pr-4">{t("usageHistory.colDesc")}</th>
                  <th className="py-2.5 pr-4 text-right">{t("usageHistory.colDelta")}</th>
                  <th className="py-2.5 pr-4 text-right">{t("usageHistory.colBalanceAfter")}</th>
                  <th className="py-2.5 text-right">{t("usageHistory.colDetail")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {items.map((entry) => {
                  const delta = parseDecimalNumber(entry.creditsDelta);
                  const roomId = entry.eventType === "ROOM_USAGE" ? entry.referenceId : null;
                  return (
                    <tr key={entry.id}>
                      <td className="py-3 pr-4 text-muted-foreground">
                        {formatDateTime(entry.createdAt, locale)}
                      </td>
                      <td className="py-3 pr-4">
                        <span className="rounded bg-muted px-2 py-0.5 text-[10px] font-semibold text-foreground">
                          {entry.eventType}
                        </span>
                      </td>
                      <td className="py-3 pr-4 text-foreground">{entry.description}</td>
                      <td
                        className={cn(
                          "py-3 pr-4 text-right tabular-nums font-semibold",
                          delta >= 0 ? "text-emerald-700" : "text-destructive"
                        )}
                      >
                        {delta >= 0 ? "+" : ""}
                        {formatCredits(delta)}
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums font-medium">
                        {formatCredits(parseDecimalNumber(entry.balanceAfter))}
                      </td>
                      <td className="py-3 text-right">
                        {roomId ? (
                          <button
                            type="button"
                            disabled={isLoadingBreakdown}
                            onClick={() => void handleOpenBreakdown(roomId)}
                            className="rounded-lg border border-border px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
                          >
                            {t("usageHistory.breakdownBtn")}
                          </button>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {breakdown && <SessionBreakdownModal breakdown={breakdown} onClose={closeBreakdown} />}
    </>
  );
}
