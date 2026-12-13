"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import {
  AdminModalShell,
  isValidAuditReason,
  parseRequiredNumber,
} from "@/components/admin/admin-modal-shell";
import type { AdminPlanItem, AdminUpdatePlanPayload } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface PlanEditModalProps {
  plan: AdminPlanItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (code: string, payload: AdminUpdatePlanPayload) => void | Promise<void>;
}

export function PlanEditModal({
  plan,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: PlanEditModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [name, setName] = useState("");
  const [priceUsd, setPriceUsd] = useState("");
  const [monthlyCredits, setMonthlyCredits] = useState("");
  const [topupBonusPct, setTopupBonusPct] = useState("0");
  const [isActive, setIsActive] = useState(true);
  const [entitlementsJson, setEntitlementsJson] = useState("{}");
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (plan) {
      setName(plan.name);
      setPriceUsd(String(plan.priceUsd));
      setMonthlyCredits(String(plan.monthlyCredits));
      setTopupBonusPct(String(plan.topupBonusPct));
      setIsActive(plan.isActive);
      setEntitlementsJson(JSON.stringify(plan.entitlements, null, 2));
      setReason("");
      setError(null);
    }
  }, [plan, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!plan || isSubmitting) return;

    const parsedPrice = parseRequiredNumber(priceUsd);
    const parsedCredits = parseRequiredNumber(monthlyCredits);
    const parsedBonus = parseRequiredNumber(topupBonusPct);
    if (
      !name.trim() ||
      !Number.isFinite(parsedPrice) ||
      parsedPrice < 0 ||
      !Number.isFinite(parsedCredits) ||
      parsedCredits < 0 ||
      !Number.isInteger(parsedBonus) ||
      parsedBonus < 0 ||
      parsedBonus > 100
    ) {
      setError(adminText("plansPricing.planModal.invalidNumber"));
      return;
    }

    let parsedEnt: unknown;
    try {
      parsedEnt = JSON.parse(entitlementsJson);
    } catch {
      setError(adminText("plansPricing.planModal.invalidJson"));
      return;
    }
    if (!parsedEnt || typeof parsedEnt !== "object" || Array.isArray(parsedEnt)) {
      setError(adminText("plansPricing.planModal.invalidJson"));
      return;
    }

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm(plan.code, {
      name: name.trim(),
      priceUsd: parsedPrice,
      monthlyCredits: parsedCredits,
      topupBonusPct: parsedBonus,
      stripePriceId: plan.stripePriceId,
      isActive,
      entitlements: parsedEnt as Record<string, unknown>,
      reason: cleanedReason,
    });
  };

  return (
    <AdminModalShell
      isOpen={plan !== null}
      titleId="plan-edit-modal-title"
      title={plan ? `${t("plansPricing.planModal.title")}: ${plan.code}` : ""}
      submitLabel={t("plansPricing.planModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="plan-name-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.planModal.nameLabel")}
          </label>
          <input
            id="plan-name-input"
            type="text"
            value={name}
            onChange={(e) => setName(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="plan-price-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.planModal.priceLabel")}
          </label>
          <input
            id="plan-price-input"
            type="number"
            step="0.01"
            value={priceUsd}
            onChange={(e) => setPriceUsd(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="plan-credits-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.planModal.monthlyCreditsLabel")}
          </label>
          <input
            id="plan-credits-input"
            type="number"
            step="0.01"
            value={monthlyCredits}
            onChange={(e) => setMonthlyCredits(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="plan-bonus-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.planModal.bonusLabel")}
          </label>
          <input
            id="plan-bonus-input"
            type="number"
            value={topupBonusPct}
            onChange={(e) => setTopupBonusPct(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={isActive}
          onChange={(e) => setIsActive(e.target.checked)}
          disabled={isSubmitting}
          className="rounded border-border"
        />
        <span>{t("plansPricing.planModal.isActiveLabel")}</span>
      </label>

      <div>
        <label htmlFor="plan-entitlements-input" className="block text-xs font-semibold text-slate-700">
          {t("plansPricing.planModal.entitlementsLabel")}
        </label>
        <textarea
          id="plan-entitlements-input"
          rows={5}
          value={entitlementsJson}
          onChange={(e) => setEntitlementsJson(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 font-mono text-[11px] focus:border-indigo-500 focus:outline-none"
        />
      </div>

      <div>
        <label htmlFor="plan-reason-input" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="plan-reason-input"
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>
    </AdminModalShell>
  );
}
