"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface HostSubscriptionModalProps {
  isOpen: boolean;
  currentPlanCode?: string;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (payload: {
    planCode: string;
    durationDays: number;
    grantMonthlyCredits: boolean;
    reason: string;
  }) => void | Promise<void>;
}

const PLAN_OPTIONS = ["FREE", "PRO", "BUSINESS", "ENTERPRISE"] as const;

export function HostSubscriptionModal({
  isOpen,
  currentPlanCode = "ENTERPRISE",
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: HostSubscriptionModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [planCode, setPlanCode] = useState(currentPlanCode);
  const [durationDays, setDurationDays] = useState("30");
  const [grantMonthlyCredits, setGrantMonthlyCredits] = useState(true);
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (!isOpen) {
      setPlanCode(currentPlanCode);
      setDurationDays("30");
      setGrantMonthlyCredits(true);
      setReason("");
      setError(null);
    }
  }, [isOpen, currentPlanCode, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const days = Number(durationDays);
    if (!Number.isInteger(days) || days < 1 || days > 3650) {
      setError(adminText("hostDetail.subModal.invalidDuration"));
      return;
    }

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm({
      planCode,
      durationDays: days,
      grantMonthlyCredits,
      reason: cleanedReason,
    });
  };

  return (
    <AdminModalShell
      isOpen={isOpen}
      titleId="sub-assign-modal-title"
      title={t("hostDetail.subModal.title")}
      submitLabel={t("hostDetail.subModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      <div>
        <label htmlFor="sub-plan-select" className="block text-xs font-semibold text-slate-700">
          {t("hostDetail.subModal.planLabel")}
        </label>
        <select
          id="sub-plan-select"
          value={planCode}
          onChange={(e) => setPlanCode(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        >
          {PLAN_OPTIONS.map((code) => (
            <option key={code} value={code}>
              {code}
            </option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="sub-duration-input" className="block text-xs font-semibold text-slate-700">
          {t("hostDetail.subModal.durationLabel")}
        </label>
        <input
          id="sub-duration-input"
          type="number"
          min={1}
          max={3650}
          value={durationDays}
          onChange={(e) => setDurationDays(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>

      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={grantMonthlyCredits}
          onChange={(e) => setGrantMonthlyCredits(e.target.checked)}
          disabled={isSubmitting}
          className="rounded border-border"
        />
        <span>{t("hostDetail.subModal.grantCreditsLabel")}</span>
      </label>

      <div>
        <label htmlFor="sub-reason-input" className="block text-xs font-semibold text-slate-700">
          {t("hostDetail.subModal.reasonLabel")}
        </label>
        <textarea
          id="sub-reason-input"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>
    </AdminModalShell>
  );
}
