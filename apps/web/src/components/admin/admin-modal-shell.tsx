"use client";

import React, { useEffect } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

export const MIN_AUDIT_REASON_LEN = 3;
export const MAX_AUDIT_REASON_LEN = 1000;

export function isValidAuditReason(value: string): boolean {
  const len = value.trim().length;
  return len >= MIN_AUDIT_REASON_LEN && len <= MAX_AUDIT_REASON_LEN;
}

export function parseRequiredNumber(raw: string): number {
  return raw.trim() === "" ? Number.NaN : Number(raw);
}

interface AdminModalShellProps {
  isOpen: boolean;
  titleId: string;
  title: string;
  description?: string;
  submitLabel: string;
  isSubmitting?: boolean;
  error?: string | null;
  onClose: () => void;
  onSubmit: (event: React.FormEvent<HTMLFormElement>) => void;
  children: React.ReactNode;
}

export function AdminModalShell({
  isOpen,
  titleId,
  title,
  description,
  submitLabel,
  isSubmitting = false,
  error = null,
  onClose,
  onSubmit,
  children,
}: AdminModalShellProps) {
  const t = useDomainTranslator(adminMessages);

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

  // Portal to body: a fixed overlay inside a `space-y-*` page wrapper picks up its child
  // margin-top and leaves a strip of the page uncovered.
  return createPortal(
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-5 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id={titleId} className="text-base font-bold text-slate-900">
              {title}
            </h2>
            {description && <p className="mt-1 text-xs text-muted-foreground">{description}</p>}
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

        <form noValidate onSubmit={onSubmit} className="mt-4 space-y-3">
          {children}

          {error && (
            <p role="alert" className="text-xs font-medium text-destructive">
              {error}
            </p>
          )}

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
              {isSubmitting ? t("confirmModal.submitting") : submitLabel}
            </button>
          </div>
        </form>
      </div>
    </div>,
    document.body
  );
}
