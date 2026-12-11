"use client";

import React, { useEffect, useState } from "react";
import {
  AdminModalShell,
  isValidAuditReason,
  parseRequiredNumber,
} from "@/components/admin/admin-modal-shell";
import type {
  AdminCreatePromoPayload,
  AdminPromoItem,
  AdminUpdatePromoPayload,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

const PROMO_CODE_RE = /^[A-Za-z0-9_-]{3,32}$/;

function toLocalDatetimeInput(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

interface PromoFormModalProps {
  isOpen: boolean;
  promo: AdminPromoItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onCreate: (payload: AdminCreatePromoPayload) => void | Promise<void>;
  onUpdate: (promoId: string, payload: AdminUpdatePromoPayload) => void | Promise<void>;
}

export function PromoFormModal({
  isOpen,
  promo,
  serverError = null,
  isSubmitting = false,
  onClose,
  onCreate,
  onUpdate,
}: PromoFormModalProps) {
  const t = useDomainTranslator(adminMessages);
  const isEdit = promo !== null;

  const [code, setCode] = useState("");
  const [creditAmount, setCreditAmount] = useState("");
  const [maxRedemptions, setMaxRedemptions] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [clearExpiresAt, setClearExpiresAt] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) return;
    if (promo) {
      setCode(promo.code);
      setCreditAmount(String(promo.creditAmount));
      setMaxRedemptions(String(promo.maxRedemptions));
      setExpiresAt(toLocalDatetimeInput(promo.expiresAt));
      setClearExpiresAt(false);
      setIsActive(promo.isActive);
    } else {
      setCode("");
      setCreditAmount("50");
      setMaxRedemptions("100");
      setExpiresAt("");
      setClearExpiresAt(false);
      setIsActive(true);
    }
    setReason("");
    setError(null);
  }, [isOpen, promo]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const cleanedCode = code.trim().toUpperCase();
    if (!isEdit && !PROMO_CODE_RE.test(cleanedCode)) {
      setError(t("promos.formModal.invalidCode"));
      return;
    }

    const parsedCredits = parseRequiredNumber(creditAmount);
    const parsedMax = parseRequiredNumber(maxRedemptions);
    if (
      !Number.isFinite(parsedCredits) ||
      parsedCredits <= 0 ||
      !Number.isInteger(parsedMax) ||
      parsedMax < 1 ||
      parsedMax > 1_000_000
    ) {
      setError(t("promos.formModal.invalidNumbers"));
      return;
    }

    if (promo && parsedMax < promo.redemptionsCount) {
      setError(t("promos.formModal.minRedemptionsError", { used: promo.redemptionsCount }));
      return;
    }

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(t("confirmModal.reasonErrorLength"));
      return;
    }

    const effectiveClearExpiry =
      clearExpiresAt || (isEdit && Boolean(promo?.expiresAt) && !expiresAt.trim());
    let isoExpiry: string | null = null;
    if (!effectiveClearExpiry && expiresAt.trim()) {
      const parsedDate = new Date(expiresAt);
      if (Number.isNaN(parsedDate.getTime())) {
        setError(t("promos.formModal.invalidExpiry"));
        return;
      }
      isoExpiry = parsedDate.toISOString();
    }
    setError(null);

    if (promo) {
      void onUpdate(promo.id, {
        creditAmount: parsedCredits,
        maxRedemptions: parsedMax,
        expiresAt: isoExpiry,
        clearExpiresAt: effectiveClearExpiry,
        isActive,
        reason: cleanedReason,
      });
    } else {
      void onCreate({
        code: cleanedCode,
        creditAmount: parsedCredits,
        maxRedemptions: parsedMax,
        expiresAt: isoExpiry,
        isActive,
        reason: cleanedReason,
      });
    }
  };

  return (
    <AdminModalShell
      isOpen={isOpen}
      titleId="promo-form-modal-title"
      title={
        promo
          ? `${t("promos.formModal.editTitle")}: ${promo.code}`
          : t("promos.formModal.createTitle")
      }
      submitLabel={
        isEdit ? t("promos.formModal.editSubmit") : t("promos.formModal.createSubmit")
      }
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      {!isEdit && (
        <div>
          <label htmlFor="promo-code-input" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.codeLabel")}
          </label>
          <input
            id="promo-code-input"
            type="text"
            value={code}
            onChange={(e) => setCode(e.target.value)}
            placeholder={t("promos.formModal.codePlaceholder")}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 font-mono text-xs uppercase focus:border-indigo-500 focus:outline-none"
          />
        </div>
      )}

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="promo-credits-input" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.creditAmountLabel")}
          </label>
          <input
            id="promo-credits-input"
            type="number"
            step="0.01"
            value={creditAmount}
            onChange={(e) => setCreditAmount(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="promo-max-input" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.maxRedemptionsLabel")}
          </label>
          <input
            id="promo-max-input"
            type="number"
            value={maxRedemptions}
            onChange={(e) => setMaxRedemptions(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      <div>
        <label htmlFor="promo-expiry-input" className="block text-xs font-semibold text-slate-700">
          {t("promos.formModal.expiresAtLabel")}
        </label>
        <input
          id="promo-expiry-input"
          type="datetime-local"
          value={clearExpiresAt ? "" : expiresAt}
          onChange={(e) => {
            setClearExpiresAt(false);
            setExpiresAt(e.target.value);
          }}
          disabled={isSubmitting || clearExpiresAt}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none disabled:opacity-50"
        />
      </div>

      {isEdit && promo?.expiresAt && (
        <label className="flex items-center gap-2 text-xs text-slate-700">
          <input
            type="checkbox"
            checked={clearExpiresAt}
            onChange={(e) => setClearExpiresAt(e.target.checked)}
            disabled={isSubmitting}
            className="rounded border-border"
          />
          <span>{t("promos.formModal.clearExpiryLabel")}</span>
        </label>
      )}

      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={isActive}
          onChange={(e) => setIsActive(e.target.checked)}
          disabled={isSubmitting}
          className="rounded border-border"
        />
        <span>{t("promos.formModal.isActiveLabel")}</span>
      </label>

      <div>
        <label htmlFor="promo-reason-input" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="promo-reason-input"
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={t("confirmModal.reasonPlaceholder")}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>
    </AdminModalShell>
  );
}
