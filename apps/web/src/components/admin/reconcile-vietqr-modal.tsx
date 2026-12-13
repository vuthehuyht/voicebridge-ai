"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import type { AdminTransactionItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface ReconcileVietqrModalProps {
  transaction: AdminTransactionItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (txId: string, payload: { bankRefCode: string; reason: string }) => void | Promise<void>;
}

export function ReconcileVietqrModal({
  transaction,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: ReconcileVietqrModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [bankRefCode, setBankRefCode] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (transaction) {
      setBankRefCode("");
      setReason("");
      setError(null);
    }
  }, [transaction, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!transaction || isSubmitting) return;

    const cleanedBankRef = bankRefCode.trim();
    if (cleanedBankRef.length < 2) {
      setError(adminText("payments.reconcileModal.invalidBankRef"));
      return;
    }
    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm(transaction.id, {
      bankRefCode: cleanedBankRef,
      reason: cleanedReason,
    });
  };

  return (
    <AdminModalShell
      isOpen={transaction !== null}
      titleId="reconcile-vietqr-modal-title"
      title={
        transaction
          ? `${t("payments.reconcileModal.title")}: ${transaction.transactionId}`
          : ""
      }
      submitLabel={t("payments.reconcileModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      <div>
        <label htmlFor="reconcile-bank-ref" className="block text-xs font-semibold text-slate-700">
          {t("payments.reconcileModal.bankRefLabel")}
        </label>
        <input
          id="reconcile-bank-ref"
          type="text"
          value={bankRefCode}
          onChange={(e) => setBankRefCode(e.target.value)}
          placeholder={t("payments.reconcileModal.bankRefPlaceholder")}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>

      <div>
        <label htmlFor="reconcile-reason" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="reconcile-reason"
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
