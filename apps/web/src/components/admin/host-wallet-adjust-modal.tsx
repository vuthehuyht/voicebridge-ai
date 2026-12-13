"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell, isValidAuditReason } from "@/components/admin/admin-modal-shell";
import type { AdminWalletBucket } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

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
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (!isOpen) {
      setBucket("TOPUP");
      setDeltaStr("");
      setExpiresDaysStr("");
      setReason("");
      setError(null);
    }
  }, [isOpen, setError]);

  const parsedDelta = Number(deltaStr);
  const showExpiresInput =
    bucket !== "TOPUP" && Number.isFinite(parsedDelta) && Math.round(parsedDelta * 100) > 0;

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    if (!Number.isFinite(parsedDelta) || Math.round(parsedDelta * 100) === 0) {
      setError(adminText("hostDetail.walletModal.invalidDelta"));
      return;
    }

    let expiresDays: number | undefined;
    if (showExpiresInput && expiresDaysStr.trim()) {
      const parsedExp = Number(expiresDaysStr);
      if (!Number.isInteger(parsedExp) || parsedExp < 1 || parsedExp > 3650) {
        setError(adminText("hostDetail.walletModal.invalidExpires"));
        return;
      }
      expiresDays = parsedExp;
    }

    const cleanedReason = reason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setError(adminText("confirmModal.reasonErrorLength"));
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

  return (
    <AdminModalShell
      isOpen={isOpen}
      titleId="wallet-adjust-modal-title"
      title={t("hostDetail.walletModal.title")}
      submitLabel={t("hostDetail.walletModal.submit")}
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      <div>
        <label htmlFor="wallet-bucket-select" className="block text-xs font-semibold text-slate-700">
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
        <label htmlFor="wallet-delta-input" className="block text-xs font-semibold text-slate-700">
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
        <label htmlFor="wallet-reason-input" className="block text-xs font-semibold text-slate-700">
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
    </AdminModalShell>
  );
}
