"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Download, RefreshCw } from "lucide-react";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import { ReconcileVietqrModal } from "@/components/admin/reconcile-vietqr-modal";
import { RefundTransactionModal } from "@/components/admin/refund-transaction-modal";
import {
  exportAdminTransactionsCsv,
  listAdminTransactions,
  reconcileAdminTransaction,
  refundAdminTransaction,
  type AdminTransactionItem,
  type AdminTransactionsQuery,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

const STATUS_BADGE_MAP: Record<string, string> = {
  SUCCEEDED: "bg-emerald-100 text-emerald-700",
  PENDING: "bg-amber-100 text-amber-800",
  EXPIRED: "bg-slate-200 text-slate-700",
  FAILED: "bg-rose-100 text-rose-700",
  REFUNDED: "bg-purple-100 text-purple-700",
};

interface AppliedFilters {
  q: string;
  provider: string;
  status: string;
  dateFrom: string;
  dateTo: string;
}

const EMPTY_FILTERS: AppliedFilters = {
  q: "",
  provider: "",
  status: "",
  dateFrom: "",
  dateTo: "",
};

export default function AdminPaymentsPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [q, setQ] = useState("");
  const [provider, setProvider] = useState("");
  const [status, setStatus] = useState("");
  const [dateFrom, setDateFrom] = useState("");
  const [dateTo, setDateTo] = useState("");
  const [appliedFilters, setAppliedFilters] = useState<AppliedFilters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<AdminTransactionItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [isLoading, setIsLoading] = useState(true);
  const [isExporting, setIsExporting] = useState(false);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();
  const [feedbackMsg, setFeedbackMsg] = useLocalizedMessage();

  const [reconcilingTx, setReconcilingTx] = useState<AdminTransactionItem | null>(null);
  const [refundingTx, setRefundingTx] = useState<AdminTransactionItem | null>(null);
  const [modalError, setModalError] = useLocalizedMessage();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const buildFilterQuery = useCallback(
    (filters: AppliedFilters): Omit<AdminTransactionsQuery, "page" | "pageSize"> => ({
      q: filters.q.trim() || undefined,
      provider: filters.provider || undefined,
      status: filters.status || undefined,
      dateFrom: filters.dateFrom ? `${filters.dateFrom}T00:00:00Z` : undefined,
      dateTo: filters.dateTo ? `${filters.dateTo}T23:59:59.999Z` : undefined,
    }),
    []
  );

  const loadTransactions = useCallback(
    async (targetPage: number, filters: AppliedFilters) => {
      const requestId = ++requestIdRef.current;
      setIsLoading(true);
      setErrorMsg(null);
      try {
        const res = await listAdminTransactions({
          ...buildFilterQuery(filters),
          page: targetPage,
          pageSize: 20,
        });
        if (requestId !== requestIdRef.current) return;
        setItems(res.items);
        setTotal(res.total);
        setPage(res.page);
        setTotalPages(res.totalPages);
      } catch (error) {
        if (requestId !== requestIdRef.current) return;
        setErrorMsg(adminApiError(error, "payments.loadError"));
      } finally {
        if (requestId === requestIdRef.current) {
          setIsLoading(false);
        }
      }
    },
    [buildFilterQuery, setErrorMsg]
  );

  useEffect(() => {
    void loadTransactions(1, appliedFilters);
  }, [loadTransactions, appliedFilters]);

  const handleFilterSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAppliedFilters({ q, provider, status, dateFrom, dateTo });
  };

  const handleExportCsv = async () => {
    if (isExporting) return;
    setIsExporting(true);
    setErrorMsg(null);
    try {
      const blob = await exportAdminTransactionsCsv(buildFilterQuery(appliedFilters));
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "voicebridge-transactions-vat.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setErrorMsg(adminApiError(error, "payments.exportError"));
    } finally {
      setIsExporting(false);
    }
  };

  const handleReconcile = async (
    txId: string,
    payload: { bankRefCode: string; reason: string }
  ) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const res = await reconcileAdminTransaction(txId, payload);
      setItems((prev) => prev.map((item) => (item.id === txId ? res.transaction : item)));
      setReconcilingTx(null);
      setFeedbackMsg(adminText("payments.reconcileSuccess"));
    } catch (error) {
      setModalError(adminApiError(error, "payments.reconcileError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleRefund = async (
    txId: string,
    payload: { deductCredits: boolean; reason: string }
  ) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const res = await refundAdminTransaction(txId, payload);
      setItems((prev) => prev.map((item) => (item.id === txId ? res.transaction : item)));
      setRefundingTx(null);
      setFeedbackMsg(adminText("payments.refundSuccess"));
    } catch (error) {
      setModalError(adminApiError(error, "payments.refundError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{t("payments.title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("payments.subtitle")}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => void handleExportCsv()}
            disabled={isExporting}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            <Download className="h-3.5 w-3.5" />
            <span>{t("payments.exportCsv")}</span>
          </button>

          <button
            type="button"
            onClick={() => void loadTransactions(page, appliedFilters)}
            disabled={isLoading}
            aria-label={tc("actions.retry")}
            className="inline-flex items-center rounded-xl border border-border bg-white p-2 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      <form
        onSubmit={handleFilterSubmit}
        className="grid gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-6"
      >
        <input
          type="text"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("payments.filters.searchPlaceholder")}
          className="rounded-xl border border-border px-3 py-1.5 text-xs lg:col-span-2"
        />

        <select
          aria-label={t("payments.filters.providerAria")}
          value={provider}
          onChange={(e) => setProvider(e.target.value)}
          className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs"
        >
          <option value="">{t("payments.filters.allProviders")}</option>
          <option value="STRIPE">STRIPE</option>
          <option value="VIETQR">VIETQR</option>
        </select>

        <select
          aria-label={t("payments.filters.statusAria")}
          value={status}
          onChange={(e) => setStatus(e.target.value)}
          className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs"
        >
          <option value="">{t("payments.filters.allStatuses")}</option>
          <option value="PENDING">PENDING</option>
          <option value="SUCCEEDED">SUCCEEDED</option>
          <option value="EXPIRED">EXPIRED</option>
          <option value="FAILED">FAILED</option>
          <option value="REFUNDED">REFUNDED</option>
        </select>

        <input
          type="date"
          aria-label={t("period.startLabel")}
          value={dateFrom}
          onChange={(e) => setDateFrom(e.target.value)}
          className="rounded-xl border border-border px-3 py-1.5 text-xs"
        />

        <div className="flex gap-2">
          <input
            type="date"
            aria-label={t("period.endLabel")}
            value={dateTo}
            onChange={(e) => setDateTo(e.target.value)}
            className="w-full rounded-xl border border-border px-3 py-1.5 text-xs"
          />
          <button
            type="submit"
            className="shrink-0 rounded-xl bg-slate-900 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            {t("payments.filters.searchButton")}
          </button>
        </div>
      </form>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadTransactions(page, appliedFilters)}
            className="rounded-lg bg-white px-3 py-1 font-semibold text-destructive shadow-xs"
          >
            {tc("actions.retry")}
          </button>
        </div>
      )}

      {feedbackMsg && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
          {feedbackMsg}
        </div>
      )}

      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        {isLoading ? (
          <div className="animate-pulse space-y-3">
            <div className="h-10 rounded-xl bg-slate-100" />
            <div className="h-10 rounded-xl bg-slate-100" />
          </div>
        ) : items.length === 0 ? (
          <p className="py-8 text-center text-xs text-muted-foreground">{t("payments.table.empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.transaction")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.host")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.providerType")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.amount")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.credits")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.status")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("payments.table.reference")}</th>
                  <th className="py-2 text-right font-semibold">{t("payments.table.actions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((tx) => {
                  const canReconcile =
                    tx.provider === "VIETQR" &&
                    (tx.status === "PENDING" || tx.status === "EXPIRED");
                  const canRefund =
                    tx.status === "SUCCEEDED" &&
                    (tx.provider === "STRIPE" || tx.provider === "VIETQR");

                  return (
                    <tr key={tx.id}>
                      <td className="py-3 pr-4">
                        <div className="font-mono font-semibold text-slate-900">
                          {tx.transactionId}
                        </div>
                        <div className="text-[11px] text-muted-foreground">
                          {new Date(tx.createdAt).toLocaleString()}
                        </div>
                      </td>
                      <td className="py-3 pr-4">
                        <div className="font-medium text-slate-900">{tx.hostEmail}</div>
                        {tx.vatInfo?.taxCode && (
                          <div className="text-[11px] text-indigo-700">
                            VAT: {tx.vatInfo.companyName ?? ""} ({tx.vatInfo.taxCode})
                          </div>
                        )}
                      </td>
                      <td className="py-3 pr-4">
                        <span className="font-semibold text-slate-800">{tx.provider}</span>
                        <span className="text-muted-foreground"> · {tx.type}</span>
                      </td>
                      <td className="py-3 pr-4 font-semibold">${tx.amountUsd.toFixed(2)}</td>
                      <td className="py-3 pr-4">
                        <div>{tx.creditsGranted.toFixed(2)} Cr</div>
                        {tx.creditsClawedBack !== null && tx.creditsClawedBack > 0 && (
                          <div className="text-[11px] text-rose-700">
                            -{tx.creditsClawedBack.toFixed(2)} Cr
                          </div>
                        )}
                      </td>
                      <td className="py-3 pr-4">
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            STATUS_BADGE_MAP[tx.status] ?? "bg-slate-100 text-slate-700"
                          }`}
                        >
                          {tx.status}
                        </span>
                        {(tx.reviewFlags ?? []).map((flag) => (
                          <span
                            key={flag}
                            data-testid="review-flag"
                            className="mt-1 block w-fit rounded-full bg-rose-100 px-2 py-0.5 text-[10px] font-bold text-rose-800"
                          >
                            {t(`payments.reviewFlag.${flag}`)}
                          </span>
                        ))}
                      </td>
                      <td className="py-3 pr-4 font-mono text-[11px] text-slate-600">
                        {tx.refundId || tx.bankRefCode || "—"}
                      </td>
                      <td className="py-3 text-right">
                        <div className="flex justify-end gap-2">
                          {canReconcile && (
                            <button
                              type="button"
                              onClick={() => {
                                setModalError(null);
                                setReconcilingTx(tx);
                              }}
                              className="rounded-xl border border-amber-300 bg-amber-50 px-2.5 py-1 text-[11px] font-semibold text-amber-800 hover:bg-amber-100"
                            >
                              {t("payments.actions.reconcile")}
                            </button>
                          )}
                          {canRefund && (
                            <button
                              type="button"
                              onClick={() => {
                                setModalError(null);
                                setRefundingTx(tx);
                              }}
                              className="rounded-xl border border-rose-200 bg-rose-50 px-2.5 py-1 text-[11px] font-semibold text-rose-700 hover:bg-rose-100"
                            >
                              {t("payments.actions.refund")}
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
          <span>{t("payments.pagination", { page, totalPages, total })}</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => void loadTransactions(page - 1, appliedFilters)}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.prevPage")}
            </button>
            <button
              type="button"
              disabled={page >= totalPages || isLoading}
              onClick={() => void loadTransactions(page + 1, appliedFilters)}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.nextPage")}
            </button>
          </div>
        </div>
      </section>

      <ReconcileVietqrModal
        transaction={reconcilingTx}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setReconcilingTx(null);
        }}
        onConfirm={handleReconcile}
      />

      <RefundTransactionModal
        transaction={refundingTx}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setRefundingTx(null);
        }}
        onConfirm={handleRefund}
      />
    </div>
  );
}
