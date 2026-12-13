"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import type { AdminTransactionItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface RefundTransactionModalProps {
  transaction: AdminTransactionItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (txId: string, payload: { deductCredits: boolean; reason: string }) => void | Promise<void>;
}

export function RefundTransactionModal({
  transaction,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: RefundTransactionModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [deductCredits, setDeductCredits] = useState(true);
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (transaction) {
      setDeductCredits(true);
      setReason("");
      setError(null);
    }
  }, [transaction, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!transaction || isSubmitting) return;

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm(transaction.id, {
      deductCredits,
      reason: cleanedReason,
    });
  };

  const summary = transaction
    ? t("payments.refundModal.summary", {
        txId: transaction.transactionId,
        provider: transaction.provider,
        amount: transaction.amountUsd.toFixed(2),
        credits: transaction.creditsGranted.toFixed(2),
      })
    : undefined;

  return (
    <AdminModalShell
      isOpen={transaction !== null}
      titleId="refund-transaction-modal-title"
      title={t("payments.refundModal.title")}
      description={summary}
      submitLabel={t("payments.refundModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      {transaction?.type === "SUBSCRIPTION" && (
        <div
          role="note"
          className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-[11px] font-medium text-amber-800"
        >
          {t("payments.refundModal.subscriptionWarning")}
        </div>
      )}

      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={deductCredits}
          onChange={(e) => setDeductCredits(e.target.checked)}
          disabled={isSubmitting}
          className="rounded border-border"
        />
        <span>{t("payments.refundModal.deductCreditsLabel")}</span>
      </label>

      <div>
        <label htmlFor="refund-reason" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="refund-reason"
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
