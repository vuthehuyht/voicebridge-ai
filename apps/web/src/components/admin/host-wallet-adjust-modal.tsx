"use client";

import React, { useEffect, useState } from "react";
import type { AdminWalletBucket } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

interface HostWalletAdjustModalProps {
  isOpen: boolean;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onConfirm: (payload: {
    bucket: AdminWalletBucket;
    creditsDelta: number;
    expiresDays?: number;
    reason: string;
  }) => void | Promise<void>;
}

export function HostWalletAdjustModal({
  isOpen,
  serverError = null,
  isSubmitting = false,
  onClose,
  onConfirm,
}: HostWalletAdjustModalProps) {
  const t = useDomainTranslator(adminMessages);
  const [bucket, setBucket] = useState<AdminWalletBucket>("TOPUP");
  const [deltaStr, setDeltaStr] = useState("");
  const [expiresDaysStr, setExpiresDaysStr] = useState("");
  const [reason, setReason] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!isOpen) {
      setBucket("TOPUP");
      setDeltaStr("");
      setExpiresDaysStr("");
      setReason("");
      setError(null);
    }
  }, [isOpen]);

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

  const parsedDelta = Number(deltaStr);
  const showExpiresInput =
    bucket !== "TOPUP" && Number.isFinite(parsedDelta) && Math.round(parsedDelta * 100) > 0;

  const handleSubmit = (event: React.FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    if (!Number.isFinite(parsedDelta) || Math.round(parsedDelta * 100) === 0) {
      setError(t("hostDetail.walletModal.invalidDelta"));
      return;
    }

    let expiresDays: number | undefined;
    if (showExpiresInput && expiresDaysStr.trim()) {
      const parsedExp = Number(expiresDaysStr);
      if (!Number.isInteger(parsedExp) || parsedExp < 1 || parsedExp > 3650) {
        setError(t("hostDetail.walletModal.invalidExpires"));
        return;
      }
      expiresDays = parsedExp;
    }

    const cleanedReason = reason.trim();
    if (cleanedReason.length < 3 || cleanedReason.length > 1000) {
      setError(t("confirmModal.reasonErrorLength"));
      return;
    }

    setError(null);
    void onConfirm({
      bucket,
      creditsDelta: Math.round(parsedDelta * 100) / 100,
      ...(expiresDays ? { expiresDays } : {}),
      reason: cleanedReason,
    });
  };

  const displayError = error ?? serverError;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="wallet-adjust-modal-title"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-white p-6 shadow-xl">
        <h3 id="wallet-adjust-modal-title" className="text-base font-bold text-slate-900">
          {t("hostDetail.walletModal.title")}
        </h3>

        <form noValidate onSubmit={handleSubmit} className="mt-4 space-y-3">
          <div>
            <label
              htmlFor="wallet-bucket-select"
              className="block text-xs font-semibold text-slate-700"
            >
              {t("hostDetail.walletModal.bucketLabel")}
            </label>
            <select
              id="wallet-bucket-select"
              value={bucket}
              onChange={(e) => setBucket(e.target.value as AdminWalletBucket)}
              disabled={isSubmitting}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
            >
              <option value="TOPUP">TOPUP</option>
              <option value="PLAN">PLAN</option>
              <option value="PROMO">PROMO</option>
            </select>
          </div>

          <div>
            <label
              htmlFor="wallet-delta-input"
              className="block text-xs font-semibold text-slate-700"
            >
              {t("hostDetail.walletModal.deltaLabel")}
            </label>
            <input
              id="wallet-delta-input"
              type="number"
              step="0.01"
              value={deltaStr}
              onChange={(e) => setDeltaStr(e.target.value)}
              disabled={isSubmitting}
              placeholder="e.g. 250 or -50"
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
            />
          </div>

          {showExpiresInput && (
            <div>
              <label
                htmlFor="wallet-expires-input"
                className="block text-xs font-semibold text-slate-700"
              >
                {t("hostDetail.walletModal.expiresLabel")}
              </label>
              <input
                id="wallet-expires-input"
                type="number"
                min={1}
                max={3650}
                value={expiresDaysStr}
                onChange={(e) => setExpiresDaysStr(e.target.value)}
                disabled={isSubmitting}
                className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}

          <div>
            <label
              htmlFor="wallet-reason-input"
              className="block text-xs font-semibold text-slate-700"
            >
              {t("hostDetail.walletModal.reasonLabel")}
            </label>
            <textarea
              id="wallet-reason-input"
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
              {isSubmitting ? t("confirmModal.submitting") : t("hostDetail.walletModal.submit")}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
