"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Plus, RefreshCw } from "lucide-react";
import { AdminConfirmReasonModal } from "@/components/admin/admin-confirm-reason-modal";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import { PromoFormModal } from "@/components/admin/promo-form-modal";
import {
  createAdminPromo,
  listAdminPromos,
  updateAdminPromo,
  type AdminCreatePromoPayload,
  type AdminPromoItem,
  type AdminUpdatePromoPayload,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface AppliedPromoFilters {
  q: string;
  statusFilter: "" | "active" | "inactive";
}

const EMPTY_FILTERS: AppliedPromoFilters = {
  q: "",
  statusFilter: "",
};

export default function AdminPromosPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [q, setQ] = useState("");
  const [statusFilter, setStatusFilter] = useState<"" | "active" | "inactive">("");
  const [appliedFilters, setAppliedFilters] = useState<AppliedPromoFilters>(EMPTY_FILTERS);
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<AdminPromoItem[]>([]);
  const [total, setTotal] = useState(0);
  const [totalPages, setTotalPages] = useState(1);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();
  const [feedbackMsg, setFeedbackMsg] = useLocalizedMessage();

  const [formOpen, setFormOpen] = useState(false);
  const [editingPromo, setEditingPromo] = useState<AdminPromoItem | null>(null);
  const [togglingPromo, setTogglingPromo] = useState<AdminPromoItem | null>(null);
  const [modalError, setModalError] = useLocalizedMessage();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadPromos = useCallback(async (targetPage: number, filters: AppliedPromoFilters) => {
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const isActive =
        filters.statusFilter === "active"
          ? true
          : filters.statusFilter === "inactive"
            ? false
            : undefined;
      const res = await listAdminPromos({
        q: filters.q.trim() || undefined,
        isActive,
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
      setErrorMsg(adminApiError(error, "promos.loadError"));
    } finally {
      if (requestId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [setErrorMsg]);

  useEffect(() => {
    void loadPromos(1, appliedFilters);
  }, [loadPromos, appliedFilters]);

  const handleFilterSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setAppliedFilters({ q, statusFilter });
  };

  const handleCreatePromo = async (payload: AdminCreatePromoPayload) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      await createAdminPromo(payload);
      setFormOpen(false);
      setEditingPromo(null);
      setFeedbackMsg(adminText("promos.saveSuccess"));
      await loadPromos(1, appliedFilters);
    } catch (error) {
      setModalError(adminApiError(error, "promos.saveError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleUpdatePromo = async (promoId: string, payload: AdminUpdatePromoPayload) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const updated = await updateAdminPromo(promoId, payload);
      setFormOpen(false);
      setEditingPromo(null);
      setFeedbackMsg(adminText("promos.saveSuccess"));
      if (appliedFilters.statusFilter !== "") {
        await loadPromos(page, appliedFilters);
      } else {
        setItems((prev) => prev.map((item) => (item.id === promoId ? updated : item)));
      }
    } catch (error) {
      setModalError(adminApiError(error, "promos.saveError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleToggleActive = async (reason: string) => {
    if (!togglingPromo || isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const updated = await updateAdminPromo(togglingPromo.id, {
        isActive: !togglingPromo.isActive,
        reason,
      });
      setTogglingPromo(null);
      setFeedbackMsg(adminText("promos.saveSuccess"));
      if (appliedFilters.statusFilter !== "") {
        await loadPromos(page, appliedFilters);
      } else {
        setItems((prev) => prev.map((item) => (item.id === updated.id ? updated : item)));
      }
    } catch (error) {
      setModalError(adminApiError(error, "promos.saveError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{t("promos.title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("promos.subtitle")}</p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => {
              setModalError(null);
              setEditingPromo(null);
              setFormOpen(true);
            }}
            className="inline-flex items-center gap-1.5 rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white hover:bg-slate-800"
          >
            <Plus className="h-3.5 w-3.5" />
            <span>{t("promos.createButton")}</span>
          </button>

          <button
            type="button"
            onClick={() => void loadPromos(page, appliedFilters)}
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
        className="flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs"
      >
        <input
          type="text"
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder={t("promos.filters.searchPlaceholder")}
          className="min-w-[220px] flex-1 rounded-xl border border-border px-3 py-1.5 text-xs"
        />

        <select
          aria-label={t("promos.filters.statusAria")}
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value as "" | "active" | "inactive")}
          className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs"
        >
          <option value="">{t("promos.filters.allStatuses")}</option>
          <option value="active">{t("plansPricing.active")}</option>
          <option value="inactive">{t("plansPricing.inactive")}</option>
        </select>

        <button
          type="submit"
          className="rounded-xl bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
        >
          {t("promos.filters.searchButton")}
        </button>
      </form>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadPromos(page, appliedFilters)}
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
          <p className="py-8 text-center text-xs text-muted-foreground">{t("promos.table.empty")}</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.code")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.type")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.creditAmount")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.redemptions")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.granted")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.breakdown")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.utilization")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.expiresAt")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("promos.table.status")}</th>
                  <th className="py-2 text-right font-semibold">{t("promos.table.actions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {items.map((promo) => {
                  const isStripe = promo.promoType === "STRIPE_DISCOUNT";
                  const valueLabel = isStripe
                    ? promo.discountType === "PERCENT"
                      ? `-${promo.discountValue ?? 0}%`
                      : `-$${(promo.discountValue ?? 0).toFixed(2)}`
                    : `${promo.creditAmount.toFixed(2)} Cr`;
                  return (
                    <tr key={promo.id}>
                      <td className="py-3 pr-4 font-mono font-bold text-indigo-700">{promo.code}</td>
                      <td className="py-3 pr-4">
                        <span
                          className={`inline-block rounded-full px-2 py-0.5 text-[10px] font-bold ${
                            isStripe
                              ? "bg-indigo-100 text-indigo-700"
                              : "bg-amber-100 text-amber-800"
                          }`}
                        >
                          {isStripe ? t("promos.table.typeStripe") : t("promos.table.typeCredit")}
                        </span>
                        {isStripe && promo.appliesTo && (
                          <div className="mt-1 text-[10px] text-slate-500">
                            {promo.appliesTo}
                            {promo.stripePromotionCodeId ? ` · ${t("promos.table.stripeSynced")}` : ""}
                          </div>
                        )}
                      </td>
                      <td className="py-3 pr-4 font-semibold">{valueLabel}</td>
                      <td className="py-3 pr-4">
                        {promo.redemptionsCount} / {promo.maxRedemptions}
                      </td>
                      <td className="py-3 pr-4">
                        {isStripe ? "—" : `${promo.stats.totalCreditsGranted.toFixed(2)} Cr`}
                      </td>
                      <td className="py-3 pr-4 text-[11px] text-slate-600">
                        {isStripe
                          ? "—"
                          : t("promos.stats.breakdownDetail", {
                              consumed: promo.stats.consumedCredits.toFixed(0),
                              active: promo.stats.activeRemainingCredits.toFixed(0),
                              expired: promo.stats.expiredCredits.toFixed(0),
                            })}
                      </td>
                      <td className="py-3 pr-4 font-semibold">
                        {isStripe ? "—" : `${promo.stats.utilizationRatePct.toFixed(1)}%`}
                      </td>
                    <td className="py-3 pr-4 text-[11px] text-slate-600">
                      {promo.expiresAt
                        ? new Date(promo.expiresAt).toLocaleDateString()
                        : t("promos.table.noExpiry")}
                    </td>
                    <td className="py-3 pr-4">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          promo.isActive
                            ? "bg-emerald-100 text-emerald-700"
                            : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {promo.isActive ? t("plansPricing.active") : t("plansPricing.inactive")}
                      </span>
                    </td>
                    <td className="py-3 text-right">
                      <div className="flex justify-end gap-2">
                        <button
                          type="button"
                          onClick={() => {
                            setModalError(null);
                            setEditingPromo(promo);
                            setFormOpen(true);
                          }}
                          className="rounded-xl border border-border bg-white px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-muted"
                        >
                          {t("promos.actions.edit")}
                        </button>
                        <button
                          type="button"
                          onClick={() => {
                            setModalError(null);
                            setTogglingPromo(promo);
                          }}
                          className="rounded-xl border border-border bg-white px-2.5 py-1 text-[11px] font-semibold text-slate-700 hover:bg-muted"
                        >
                          {promo.isActive
                            ? t("promos.actions.deactivate")
                            : t("promos.actions.activate")}
                        </button>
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
          <span>{t("promos.pagination", { page, totalPages, total })}</span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => void loadPromos(page - 1, appliedFilters)}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.prevPage")}
            </button>
            <button
              type="button"
              disabled={page >= totalPages || isLoading}
              onClick={() => void loadPromos(page + 1, appliedFilters)}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.nextPage")}
            </button>
          </div>
        </div>
      </section>

      <PromoFormModal
        isOpen={formOpen}
        promo={editingPromo}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setFormOpen(false);
          setEditingPromo(null);
        }}
        onCreate={handleCreatePromo}
        onUpdate={handleUpdatePromo}
      />

      <AdminConfirmReasonModal
        isOpen={togglingPromo !== null}
        title={
          togglingPromo?.isActive
            ? `${t("promos.toggleModal.deactivateTitle")}: ${togglingPromo.code}`
            : `${t("promos.toggleModal.activateTitle")}: ${togglingPromo?.code ?? ""}`
        }
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setTogglingPromo(null);
        }}
        onConfirm={handleToggleActive}
      />
    </div>
  );
}
