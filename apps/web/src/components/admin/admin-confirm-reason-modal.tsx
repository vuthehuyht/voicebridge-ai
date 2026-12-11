"use client";

import React, { useEffect, useState } from "react";
import { X } from "lucide-react";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

const MIN_REASON_LEN = 3;
const MAX_REASON_LEN = 1000;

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
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setReason("");
      setError(null);
    }
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, isSubmitting, onClose]);

  if (!isOpen) {
    return null;
  }

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) {
      return;
    }
    const cleaned = reason.trim();
    if (cleaned.length < MIN_REASON_LEN || cleaned.length > MAX_REASON_LEN) {
      setError(t("confirmModal.reasonErrorLength"));
      return;
    }
    setError(null);
    await onConfirm(cleaned);
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-xs"
      role="dialog"
      aria-modal="true"
      aria-labelledby="admin-confirm-modal-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-5 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2
              id="admin-confirm-modal-title"
              className="text-base font-bold text-slate-900"
            >
              {title}
            </h2>
            {description && (
              <p className="mt-1 text-xs text-muted-foreground">{description}</p>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label={t("confirmModal.cancel")}
            className="rounded-lg p-1 text-muted-foreground transition-colors hover:bg-muted disabled:opacity-50"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-3">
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
            {(error || serverError) && (
              <p role="alert" className="mt-1 text-xs font-medium text-destructive">
                {error ?? serverError}
              </p>
            )}
          </div>

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              onClick={onClose}
              disabled={isSubmitting}
              className="rounded-xl border border-border bg-white px-3.5 py-2 text-xs font-semibold text-foreground transition-colors hover:bg-muted disabled:opacity-50"
            >
              {t("confirmModal.cancel")}
            </button>
            <button
              type="submit"
              disabled={isSubmitting}
              className="rounded-xl bg-slate-900 px-3.5 py-2 text-xs font-semibold text-white transition-colors hover:bg-slate-800 disabled:opacity-60"
            >
              {isSubmitting ? t("confirmModal.submitting") : t("confirmModal.confirm")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
