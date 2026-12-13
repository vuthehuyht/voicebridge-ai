"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import type { AdminCreditPackItem, AdminUpdateCreditPackPayload } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface CreditPackEditModalProps {
  pack: AdminCreditPackItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (code: string, payload: AdminUpdateCreditPackPayload) => void | Promise<void>;
}

export function CreditPackEditModal({
  pack,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: CreditPackEditModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [name, setName] = useState("");
  const [priceUsd, setPriceUsd] = useState("");
  const [baseCredits, setBaseCredits] = useState("");
  const [isActive, setIsActive] = useState(true);
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (pack) {
      setName(pack.name);
      setPriceUsd(String(pack.priceUsd));
      setBaseCredits(String(pack.baseCredits));
      setIsActive(pack.isActive);
      setReason("");
      setError(null);
    }
  }, [pack, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!pack || isSubmitting) return;

    const parsedPrice = Number(priceUsd);
    const parsedCredits = Number(baseCredits);
    if (
      !name.trim() ||
      !Number.isFinite(parsedPrice) ||
      parsedPrice <= 0 ||
      !Number.isFinite(parsedCredits) ||
      parsedCredits <= 0
    ) {
      setError(adminText("plansPricing.packModal.invalidNumber"));
      return;
    }

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm(pack.code, {
      name: name.trim(),
      priceUsd: parsedPrice,
      baseCredits: parsedCredits,
      stripePriceId: pack.stripePriceId,
      isActive,
      reason: cleanedReason,
    });
  };

  return (
    <AdminModalShell
      isOpen={pack !== null}
      titleId="pack-edit-modal-title"
      title={pack ? `${t("plansPricing.packModal.title")}: ${pack.code}` : ""}
      submitLabel={t("plansPricing.packModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      <div>
        <label htmlFor="pack-name-input" className="block text-xs font-semibold text-slate-700">
          {t("plansPricing.packModal.nameLabel")}
        </label>
        <input
          id="pack-name-input"
          type="text"
          value={name}
          onChange={(e) => setName(e.target.value)}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="pack-price-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.packModal.priceLabel")}
          </label>
          <input
            id="pack-price-input"
            type="number"
            step="0.01"
            value={priceUsd}
            onChange={(e) => setPriceUsd(e.target.value)}
            disabled={isSubmitting}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
        <div>
          <label htmlFor="pack-credits-input" className="block text-xs font-semibold text-slate-700">
            {t("plansPricing.packModal.creditsLabel")}
          </label>
          <input
            id="pack-credits-input"
            type="number"
            step="0.01"
            value={baseCredits}
            onChange={(e) => setBaseCredits(e.target.value)}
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
        <span>{t("plansPricing.packModal.isActiveLabel")}</span>
      </label>

      <div>
        <label htmlFor="pack-reason-input" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="pack-reason-input"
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
