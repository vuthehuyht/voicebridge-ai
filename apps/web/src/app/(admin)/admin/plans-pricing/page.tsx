"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import { isValidAuditReason, parseRequiredNumber } from "@/components/admin/admin-modal-shell";
import { CreditPackEditModal } from "@/components/admin/credit-pack-edit-modal";
import { PlanEditModal } from "@/components/admin/plan-edit-modal";
import {
  getAdminPricing,
  listAdminCreditPacks,
  listAdminPlans,
  updateAdminCreditPack,
  updateAdminPlan,
  updateAdminPricing,
  type AdminCreditPackItem,
  type AdminPlanItem,
  type AdminPricingConfigItem,
  type AdminPricingResponse,
  type AdminUpdateCreditPackPayload,
  type AdminUpdatePlanPayload,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

type PricingTab = "plans" | "packs" | "pricing";

interface PricingDraft {
  baseCreditsPerMin: string;
  extraLangCreditsPerMin: string;
  sttCreditsPerMin: string;
  mtCreditsPer1kChars: string;
  ttsCreditsPer1kChars: string;
  listenerCreditsPer100Min: string;
  aiSummaryProCredits: string;
  aiSummaryBusinessCredits: string;
  sttCogsUsdPerMin: string;
  mtCogsUsdPer1kChars: string;
  ttsCogsUsdPer1kChars: string;
  fanoutCogsUsdPer100Min: string;
  usdToVndRate: string;
  reason: string;
}

function toDraft(active: AdminPricingConfigItem | null): PricingDraft {
  return {
    baseCreditsPerMin: String(active?.baseCreditsPerMin ?? 5.0),
    extraLangCreditsPerMin: String(active?.extraLangCreditsPerMin ?? 2.0),
    sttCreditsPerMin: String(active?.sttCreditsPerMin ?? 5.5),
    mtCreditsPer1kChars: String(active?.mtCreditsPer1kChars ?? 3.5),
    ttsCreditsPer1kChars: String(active?.ttsCreditsPer1kChars ?? 4.0),
    listenerCreditsPer100Min: String(active?.listenerCreditsPer100Min ?? 0.5),
    aiSummaryProCredits: String(active?.aiSummaryProCredits ?? 15),
    aiSummaryBusinessCredits: String(active?.aiSummaryBusinessCredits ?? 25),
    sttCogsUsdPerMin: String(active?.sttCogsUsdPerMin ?? 0.024),
    mtCogsUsdPer1kChars: String(active?.mtCogsUsdPer1kChars ?? 0.015),
    ttsCogsUsdPer1kChars: String(active?.ttsCogsUsdPer1kChars ?? 0.016),
    fanoutCogsUsdPer100Min: String(active?.fanoutCogsUsdPer100Min ?? 0.002),
    usdToVndRate: String(active?.usdToVndRate ?? 25500),
    reason: "",
  };
}

export default function AdminPlansPricingPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [tab, setTab] = useState<PricingTab>("plans");
  const [plans, setPlans] = useState<AdminPlanItem[]>([]);
  const [packs, setPacks] = useState<AdminCreditPackItem[]>([]);
  const [pricing, setPricing] = useState<AdminPricingResponse | null>(null);
  const [draft, setDraft] = useState<PricingDraft>(() => toDraft(null));

  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();
  const [feedbackMsg, setFeedbackMsg] = useLocalizedMessage();

  const [editingPlan, setEditingPlan] = useState<AdminPlanItem | null>(null);
  const [editingPack, setEditingPack] = useState<AdminCreditPackItem | null>(null);
  const [modalError, setModalError] = useLocalizedMessage();
  const [pricingFormError, setPricingFormError] = useLocalizedMessage();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadAll = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const [plansRes, packsRes, pricingRes] = await Promise.all([
        listAdminPlans(),
        listAdminCreditPacks(),
        getAdminPricing(),
      ]);
      if (requestId !== requestIdRef.current) return;
      setPlans(plansRes.items);
      setPacks(packsRes.items);
      setPricing(pricingRes);
      setDraft(toDraft(pricingRes.active));
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      setErrorMsg(adminApiError(error, "plansPricing.loadError"));
    } finally {
      if (requestId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [setErrorMsg]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleSavePlan = async (code: string, payload: AdminUpdatePlanPayload) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const updated = await updateAdminPlan(code, payload);
      setPlans((prev) => prev.map((p) => (p.code === code ? updated : p)));
      setEditingPlan(null);
      setFeedbackMsg(adminText("plansPricing.saveSuccess"));
    } catch (error) {
      setModalError(adminApiError(error, "plansPricing.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSavePack = async (code: string, payload: AdminUpdateCreditPackPayload) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const updated = await updateAdminCreditPack(code, payload);
      setPacks((prev) => prev.map((p) => (p.code === code ? updated : p)));
      setEditingPack(null);
      setFeedbackMsg(adminText("plansPricing.saveSuccess"));
    } catch (error) {
      setModalError(adminApiError(error, "plansPricing.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handlePublishPricing = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const baseRate = parseRequiredNumber(draft.baseCreditsPerMin);
    const extraLangRate = parseRequiredNumber(draft.extraLangCreditsPerMin);
    const stt = parseRequiredNumber(draft.sttCreditsPerMin);
    const mt = parseRequiredNumber(draft.mtCreditsPer1kChars);
    const tts = parseRequiredNumber(draft.ttsCreditsPer1kChars);
    const listener = parseRequiredNumber(draft.listenerCreditsPer100Min);
    const aiPro = parseRequiredNumber(draft.aiSummaryProCredits);
    const aiBiz = parseRequiredNumber(draft.aiSummaryBusinessCredits);
    const sttCogs = parseRequiredNumber(draft.sttCogsUsdPerMin);
    const mtCogs = parseRequiredNumber(draft.mtCogsUsdPer1kChars);
    const ttsCogs = parseRequiredNumber(draft.ttsCogsUsdPer1kChars);
    const fanoutCogs = parseRequiredNumber(draft.fanoutCogsUsdPer100Min);
    const vndRate = parseRequiredNumber(draft.usdToVndRate);

    const positiveOk = [baseRate, stt, mt, tts].every((v) => Number.isFinite(v) && v > 0);
    const nonNegOk = [
      extraLangRate,
      listener,
      aiPro,
      aiBiz,
      sttCogs,
      mtCogs,
      ttsCogs,
      fanoutCogs,
    ].every(
      (v) => Number.isFinite(v) && v >= 0
    );
    const vndOk = Number.isInteger(vndRate) && vndRate >= 1000 && vndRate <= 1_000_000;

    if (!positiveOk || !nonNegOk || !vndOk) {
      setPricingFormError(adminText("plansPricing.pricingForm.invalidNumbers"));
      return;
    }

    const cleanedReason = draft.reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setPricingFormError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setIsSubmitting(true);
    setPricingFormError(null);
    setFeedbackMsg(null);
    try {
      const res = await updateAdminPricing({
        baseCreditsPerMin: baseRate,
        extraLangCreditsPerMin: extraLangRate,
        sttCreditsPerMin: stt,
        mtCreditsPer1kChars: mt,
        ttsCreditsPer1kChars: tts,
        listenerCreditsPer100Min: listener,
        aiSummaryProCredits: aiPro,
        aiSummaryBusinessCredits: aiBiz,
        sttCogsUsdPerMin: sttCogs,
        mtCogsUsdPer1kChars: mtCogs,
        ttsCogsUsdPer1kChars: ttsCogs,
        fanoutCogsUsdPer100Min: fanoutCogs,
        usdToVndRate: vndRate,
        reason: cleanedReason,
      });
      setPricing(res);
      setDraft(toDraft(res.active));
      setFeedbackMsg(adminText("plansPricing.saveSuccess"));
    } catch (error) {
      setPricingFormError(adminApiError(error, "plansPricing.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{t("plansPricing.title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("plansPricing.subtitle")}</p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-border bg-slate-50 p-1">
            {(["plans", "packs", "pricing"] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  tab === key
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {t(`plansPricing.tabs.${key}`)}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => void loadAll()}
            disabled={isLoading}
            aria-label={tc("actions.retry")}
            className="inline-flex items-center rounded-xl border border-border bg-white p-2 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadAll()}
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

      {isLoading ? (
        <div className="animate-pulse rounded-2xl border border-border bg-white p-6">
          <div className="h-32 rounded-xl bg-slate-100" />
        </div>
      ) : tab === "plans" ? (
        <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.code")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.name")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.priceUsd")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.monthlyCredits")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.bonusPct")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.status")}</th>
                  <th className="py-2 text-right font-semibold">{t("hosts.table.actions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {plans.map((plan) => (
                  <tr key={plan.code}>
                    <td className="py-3 pr-4 font-bold text-indigo-700">{plan.code}</td>
                    <td className="py-3 pr-4 font-medium text-slate-900">{plan.name}</td>
                    <td className="py-3 pr-4">${plan.priceUsd.toFixed(2)}</td>
                    <td className="py-3 pr-4">{plan.monthlyCredits.toFixed(2)} Cr</td>
                    <td className="py-3 pr-4">+{plan.topupBonusPct}%</td>
                    <td className="py-3 pr-4">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          plan.isActive
                            ? "bg-emerald-100 text-emerald-700"
                            : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {plan.isActive ? t("plansPricing.active") : t("plansPricing.inactive")}
                      </span>
                    </td>
                    <td className="py-3 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setModalError(null);
                          setEditingPlan(plan);
                        }}
                        className="rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                      >
                        {t("plansPricing.editAction")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : tab === "packs" ? (
        <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.code")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.name")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.priceUsd")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.baseCredits")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("plansPricing.table.status")}</th>
                  <th className="py-2 text-right font-semibold">{t("hosts.table.actions")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {packs.map((pack) => (
                  <tr key={pack.code}>
                    <td className="py-3 pr-4 font-bold text-indigo-700">{pack.code}</td>
                    <td className="py-3 pr-4 font-medium text-slate-900">{pack.name}</td>
                    <td className="py-3 pr-4">${pack.priceUsd.toFixed(2)}</td>
                    <td className="py-3 pr-4">{pack.baseCredits.toFixed(2)} Cr</td>
                    <td className="py-3 pr-4">
                      <span
                        className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                          pack.isActive
                            ? "bg-emerald-100 text-emerald-700"
                            : "bg-slate-200 text-slate-700"
                        }`}
                      >
                        {pack.isActive ? t("plansPricing.active") : t("plansPricing.inactive")}
                      </span>
                    </td>
                    <td className="py-3 text-right">
                      <button
                        type="button"
                        onClick={() => {
                          setModalError(null);
                          setEditingPack(pack);
                        }}
                        className="rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                      >
                        {t("plansPricing.editAction")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : (
        <div className="space-y-6">
          <form
            noValidate
            onSubmit={(e) => void handlePublishPricing(e)}
            className="rounded-2xl border border-border bg-white p-5 shadow-xs space-y-4"
          >
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-bold text-slate-900">
                {t("plansPricing.pricingForm.title")}
              </h2>
              {pricing?.active && (
                <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                  v{pricing.active.version}
                </span>
              )}
            </div>

            <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
              <div>
                <label
                  htmlFor="pricing-base-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.baseCreditsLabel")}
                </label>
                <input
                  id="pricing-base-cr"
                  type="number"
                  step="0.01"
                  value={draft.baseCreditsPerMin}
                  onChange={(e) => setDraft({ ...draft, baseCreditsPerMin: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-extra-lang-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.extraLangCreditsLabel")}
                </label>
                <input
                  id="pricing-extra-lang-cr"
                  type="number"
                  step="0.01"
                  value={draft.extraLangCreditsPerMin}
                  onChange={(e) => setDraft({ ...draft, extraLangCreditsPerMin: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-stt-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.sttCreditsLabel")}
                </label>
                <input
                  id="pricing-stt-cr"
                  type="number"
                  step="0.0001"
                  value={draft.sttCreditsPerMin}
                  onChange={(e) => setDraft({ ...draft, sttCreditsPerMin: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-mt-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.mtCreditsLabel")}
                </label>
                <input
                  id="pricing-mt-cr"
                  type="number"
                  step="0.0001"
                  value={draft.mtCreditsPer1kChars}
                  onChange={(e) => setDraft({ ...draft, mtCreditsPer1kChars: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-tts-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.ttsCreditsLabel")}
                </label>
                <input
                  id="pricing-tts-cr"
                  type="number"
                  step="0.0001"
                  value={draft.ttsCreditsPer1kChars}
                  onChange={(e) => setDraft({ ...draft, ttsCreditsPer1kChars: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-listener-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.listenerCreditsLabel")}
                </label>
                <input
                  id="pricing-listener-cr"
                  type="number"
                  step="0.0001"
                  value={draft.listenerCreditsPer100Min}
                  onChange={(e) => setDraft({ ...draft, listenerCreditsPer100Min: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-ai-pro-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.aiSummaryProLabel")}
                </label>
                <input
                  id="pricing-ai-pro-cr"
                  type="number"
                  step="0.01"
                  value={draft.aiSummaryProCredits}
                  onChange={(e) => setDraft({ ...draft, aiSummaryProCredits: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-ai-biz-cr"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.aiSummaryBusinessLabel")}
                </label>
                <input
                  id="pricing-ai-biz-cr"
                  type="number"
                  step="0.01"
                  value={draft.aiSummaryBusinessCredits}
                  onChange={(e) => setDraft({ ...draft, aiSummaryBusinessCredits: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-stt-cogs"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.sttCogsLabel")}
                </label>
                <input
                  id="pricing-stt-cogs"
                  type="number"
                  step="0.000001"
                  value={draft.sttCogsUsdPerMin}
                  onChange={(e) => setDraft({ ...draft, sttCogsUsdPerMin: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-mt-cogs"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.mtCogsLabel")}
                </label>
                <input
                  id="pricing-mt-cogs"
                  type="number"
                  step="0.000001"
                  value={draft.mtCogsUsdPer1kChars}
                  onChange={(e) => setDraft({ ...draft, mtCogsUsdPer1kChars: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-tts-cogs"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.ttsCogsLabel")}
                </label>
                <input
                  id="pricing-tts-cogs"
                  type="number"
                  step="0.000001"
                  value={draft.ttsCogsUsdPer1kChars}
                  onChange={(e) => setDraft({ ...draft, ttsCogsUsdPer1kChars: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-fanout-cogs"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.fanoutCogsLabel")}
                </label>
                <input
                  id="pricing-fanout-cogs"
                  type="number"
                  step="0.000001"
                  value={draft.fanoutCogsUsdPer100Min}
                  onChange={(e) => setDraft({ ...draft, fanoutCogsUsdPer100Min: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
              <div>
                <label
                  htmlFor="pricing-vnd-rate"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("plansPricing.pricingForm.vndRateLabel")}
                </label>
                <input
                  id="pricing-vnd-rate"
                  type="number"
                  value={draft.usdToVndRate}
                  onChange={(e) => setDraft({ ...draft, usdToVndRate: e.target.value })}
                  className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
                />
              </div>
            </div>

            <div>
              <label
                htmlFor="pricing-reason-input"
                className="block text-xs font-semibold text-slate-700"
              >
                {t("confirmModal.reasonLabel")}
              </label>
              <input
                id="pricing-reason-input"
                type="text"
                value={draft.reason}
                onChange={(e) => setDraft({ ...draft, reason: e.target.value })}
                placeholder={t("confirmModal.reasonPlaceholder")}
                className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
              />
            </div>

            {pricingFormError && (
              <p role="alert" className="text-xs font-medium text-destructive">
                {pricingFormError}
              </p>
            )}

            <div className="flex justify-end">
              <button
                type="submit"
                disabled={isSubmitting}
                className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
              >
                {isSubmitting
                  ? t("confirmModal.submitting")
                  : t("plansPricing.pricingForm.publishButton")}
              </button>
            </div>
          </form>

          <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">
              {t("plansPricing.pricingForm.historyTitle")}
            </h2>
            <div className="mt-3 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-muted-foreground">
                  <tr>
                    <th className="py-2 pr-4 font-semibold">{t("plansPricing.history.version")}</th>
                    <th className="py-2 pr-4 font-semibold">{t("plansPricing.history.rates")}</th>
                    <th className="py-2 pr-4 font-semibold">{t("plansPricing.history.fxRate")}</th>
                    <th className="py-2 pr-4 font-semibold">{t("plansPricing.history.reason")}</th>
                    <th className="py-2 font-semibold">{t("plansPricing.table.status")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border">
                  {(pricing?.history ?? []).map((item) => (
                    <tr key={item.id}>
                      <td className="py-2.5 pr-4 font-bold">v{item.version}</td>
                      <td className="py-2.5 pr-4">
                        <span className="font-semibold text-slate-900">
                          {item.baseCreditsPerMin} Cr + {item.extraLangCreditsPerMin}/lang
                        </span>
                        <span className="block text-[11px] text-muted-foreground">
                          COGS/legacy: {item.sttCreditsPerMin} / {item.mtCreditsPer1kChars} /{" "}
                          {item.ttsCreditsPer1kChars}
                        </span>
                      </td>
                      <td className="py-2.5 pr-4">{item.usdToVndRate.toLocaleString()}</td>
                      <td className="py-2.5 pr-4 text-slate-700">{item.reason}</td>
                      <td className="py-2.5">
                        {item.isActive ? t("plansPricing.active") : t("plansPricing.inactive")}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </div>
      )}

      <PlanEditModal
        plan={editingPlan}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setEditingPlan(null);
        }}
        onConfirm={handleSavePlan}
      />

      <CreditPackEditModal
        pack={editingPack}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setEditingPack(null);
        }}
        onConfirm={handleSavePack}
      />
    </div>
  );
}
