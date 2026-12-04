"use client";

import React, { useEffect, useState } from "react";
import { Download, Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { getStatusBadgeClass } from "@/lib/plan-display";
import { cn, formatCredits, formatDateTime, parseDecimalNumber } from "@/lib/utils";
import {
  type TopupTransactionItem,
  downloadTransactionReceipt,
  listTopupHistory,
} from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";

interface TopupHistoryTabProps {
  /** Receipts are issued as VAT invoices for plans with the VAT entitlement. */
  allowVatInvoice: boolean;
  /** Bumped by the page's Retry button to refetch. */
  reloadNonce: number;
  feedback: BillingFeedback;
}

export function TopupHistoryTab({ allowVatInvoice, reloadNonce, feedback }: TopupHistoryTabProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const [items, setItems] = useState<TopupTransactionItem[]>([]);
  const [filterType, setFilterType] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [downloadingReceiptId, setDownloadingReceiptId] = useState<string | null>(null);
  const { showError } = feedback;

  useEffect(() => {
    let cancelled = false;
    const fetchHistory = async () => {
      setIsLoading(true);
      try {
        const res = await listTopupHistory({ type: filterType || undefined, page: 1, limit: 25 });
        if (!cancelled) {
          setItems(res.items);
        }
      } catch (err) {
        if (!cancelled) {
          showError(
            apiErrorMessage(
              err,
              translateFromDictionary(billingMessages, getCurrentLocale(), "topupHistory.loadError")
            )
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoading(false);
        }
      }
    };
    void fetchHistory();
    return () => {
      cancelled = true;
    };
  }, [filterType, reloadNonce, showError]);

  const handleDownloadReceipt = async (tx: TopupTransactionItem) => {
    setDownloadingReceiptId(tx.id);
    feedback.clearError();
    try {
      const blob = await downloadTransactionReceipt(tx.id, { vat: allowVatInvoice });
      saveBlobAs(blob, `receipt-${tx.transactionId}.pdf`);
    } catch (error) {
      feedback.showError(apiErrorMessage(error, t("topupHistory.receiptError")));
    } finally {
      setDownloadingReceiptId(null);
    }
  };

  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h2 className="text-base font-bold text-foreground">{t("topupHistory.title")}</h2>
          <p className="text-xs text-muted-foreground">{t("topupHistory.subtitle")}</p>
        </div>
        <select
          aria-label={t("topupHistory.filterAria")}
          value={filterType}
          onChange={(e) => setFilterType(e.target.value)}
          className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
        >
          <option value="">{t("topupHistory.filterAll")}</option>
          <option value="SUBSCRIPTION">Subscription</option>
          <option value="TOP_UP">Top-up Pack</option>
          <option value="AUTO_TOP_UP">Auto Top-up</option>
          <option value="PROMO_CREDIT">Promo Credit</option>
        </select>
      </div>

      {isLoading ? (
        <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
          <Loader2 className="mr-2 h-4 w-4 animate-spin" />
          {t("topupHistory.loading")}
        </div>
      ) : items.length === 0 ? (
        <p className="py-10 text-center text-xs text-muted-foreground">
          {t("topupHistory.empty")}
        </p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-border text-[11px] uppercase text-muted-foreground">
              <tr>
                <th className="py-2.5 pr-4">{t("topupHistory.colTime")}</th>
                <th className="py-2.5 pr-4">{t("topupHistory.colType")}</th>
                <th className="py-2.5 pr-4">{t("topupHistory.colProvider")}</th>
                <th className="py-2.5 pr-4 text-right">{t("topupHistory.colAmount")}</th>
                <th className="py-2.5 pr-4 text-right">{t("topupHistory.colCredits")}</th>
                <th className="py-2.5 pr-4">{t("topupHistory.colStatus")}</th>
                <th className="py-2.5 text-right">{t("topupHistory.colReceipt")}</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-border/60">
              {items.map((tx) => (
                <tr key={tx.id}>
                  <td className="py-3 pr-4 text-muted-foreground">
                    {formatDateTime(tx.createdAt, locale)}
                  </td>
                  <td className="py-3 pr-4 font-semibold text-foreground">
                    {tx.type}
                    {(tx.planCode || tx.packCode) && (
                      <span className="ml-1.5 rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                        {tx.planCode ?? tx.packCode}
                      </span>
                    )}
                  </td>
                  <td className="py-3 pr-4 text-muted-foreground">{tx.provider}</td>
                  <td className="py-3 pr-4 text-right tabular-nums font-medium">
                    ${parseDecimalNumber(tx.amountUsd).toFixed(2)}
                  </td>
                  <td className="py-3 pr-4 text-right tabular-nums font-semibold text-emerald-700">
                    +{formatCredits(parseDecimalNumber(tx.creditsGranted))}
                    {parseDecimalNumber(tx.bonusCredits) > 0 && (
                      <span className="block text-[10px] text-muted-foreground">
                        {t("topupHistory.bonusLine", {
                          bonus: formatCredits(parseDecimalNumber(tx.bonusCredits)),
                        })}
                      </span>
                    )}
                  </td>
                  <td className="py-3 pr-4">
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.5 text-[10px] font-semibold",
                        getStatusBadgeClass(tx.status)
                      )}
                    >
                      {tx.status}
                    </span>
                  </td>
                  <td className="py-3 text-right">
                    {tx.receiptUrl ? (
                      <button
                        type="button"
                        disabled={downloadingReceiptId === tx.id}
                        onClick={() => void handleDownloadReceipt(tx)}
                        className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-muted disabled:opacity-60"
                      >
                        <Download className="h-3 w-3" />
                        <span>{allowVatInvoice ? "VAT PDF" : "PDF"}</span>
                      </button>
                    ) : (
                      <span className="text-muted-foreground">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
