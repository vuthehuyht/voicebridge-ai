"use client";

import React, { useEffect, useState } from "react";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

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
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setPlanCode(currentPlanCode);
      setDurationDays("30");
      setGrantMonthlyCredits(true);
      setReason("");
      setError(null);
    }
  }, [isOpen, currentPlanCode]);

  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  if (!isOpen) return null;

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    const days = Number(durationDays);
    if (!Number.isInteger(days) || days < 1 || days > 3650) {
      setError(t("hostDetail.subModal.invalidDuration"));
      return;
    }

    const cleanedReason = reason.trim();
    if (cleanedReason.length < 3 || cleanedReason.length > 1000) {
      setError(t("confirmModal.reasonErrorLength"));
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

  const displayError = error ?? serverError;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="sub-assign-modal-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-6 shadow-xl">
        <h3 id="sub-assign-modal-title" className="text-base font-bold text-slate-900">
          {t("hostDetail.subModal.title")}
        </h3>

        <form noValidate onSubmit={handleSubmit} className="mt-4 space-y-3">
          <div>
            <label
              htmlFor="sub-plan-select"
              className="block text-xs font-semibold text-slate-700"
            >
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
            <label
              htmlFor="sub-duration-input"
              className="block text-xs font-semibold text-slate-700"
            >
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
            <label
              htmlFor="sub-reason-input"
              className="block text-xs font-semibold text-slate-700"
            >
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

          {displayError && (
            <p role="alert" className="text-xs font-medium text-destructive">
              {displayError}
            </p>
          )}

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={onClose}
              className="rounded-xl border border-border bg-white px-4 py-2 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
            >
              {t("confirmModal.cancel")}
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
            >
              {isSubmitting ? t("confirmModal.submitting") : t("hostDetail.subModal.submit")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
