"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

interface AdminConfirmReasonModalProps {
  isOpen: boolean;
  title: string;
  description?: string;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (reason: string) => void | Promise<void>;
}

export function AdminConfirmReasonModal({
  isOpen,
  title,
  description,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: AdminConfirmReasonModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (!isOpen) {
      setReason("");
      setError(null);
    }
  }, [isOpen, setError]);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const cleaned = reason.trim();
    if (!isValidAuditReason(cleaned)) {
      setError(adminText("confirmModal.reasonErrorLength"));
      return;
    }
    setError(null);
    await onConfirm(cleaned);
  };

  return (
    <AdminModalShell
      isOpen={isOpen}
      titleId="admin-confirm-modal-title"
      title={title}
      description={description}
      submitLabel={t("confirmModal.confirm")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={(e) => void handleSubmit(e)}
    >
      <div>
        <label
          htmlFor="admin-audit-reason-input"
          className="block text-xs font-semibold text-slate-800"
        >
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="admin-audit-reason-input"
          rows={3}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={t("confirmModal.reasonPlaceholder")}
          disabled={isSubmitting}
          className="mt-1.5 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs text-foreground placeholder:text-muted-foreground focus:border-indigo-500 focus:outline-none"
        />
      </div>
    </AdminModalShell>
  );
}
