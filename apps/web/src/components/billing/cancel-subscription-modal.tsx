"use client";

import React, { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { type SubscriptionDetail, cancelMySubscription } from "@/lib/plan-api";

interface CancelSubscriptionModalProps {
  planName?: string;
  periodEndFormatted: string | null;
  onClose: () => void;
  /** Called with the updated subscription once cancel-at-period-end is recorded. */
  onCancelled: (updated: SubscriptionDetail) => void;
  /** Runs before the API call so stale page banners never sit next to the modal result. */
  onBeforeCancel: () => void;
}

export function CancelSubscriptionModal({
  planName,
  periodEndFormatted,
  onClose,
  onCancelled,
  onBeforeCancel,
}: CancelSubscriptionModalProps) {
  const t = useDomainTranslator(billingMessages);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const keepPlanButtonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    keepPlanButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isCancelling) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isCancelling, onClose]);

  const handleConfirmCancel = async () => {
    setIsCancelling(true);
    setCancelError(null);
    onBeforeCancel();
    try {
      onCancelled(await cancelMySubscription());
    } catch (error) {
      setCancelError(apiErrorMessage(error, t("cancelModal.error")));
      setIsCancelling(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("cancelModal.ariaLabel")}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isCancelling) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <h3 className="text-base font-bold text-foreground">{t("cancelModal.title")}</h3>
        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
          {t("cancelModal.descPrefix")}{" "}
          <span className="font-semibold text-foreground">{planName}</span>{" "}
          {periodEndFormatted ? (
            <>
              {t("cancelModal.descWithDatePrefix")}{" "}
              <span className="font-semibold text-foreground">{periodEndFormatted}</span>
            </>
          ) : (
            t("cancelModal.descNoDate")
          )}
          {t("cancelModal.descSuffix")}
        </p>
        {cancelError && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
          >
            {cancelError}
          </div>
        )}
        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            ref={keepPlanButtonRef}
            type="button"
            disabled={isCancelling}
            onClick={onClose}
            className="h-9 rounded-lg border border-border px-4 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            {t("cancelModal.keepBtn")}
          </button>
          <button
            type="button"
            disabled={isCancelling}
            onClick={() => void handleConfirmCancel()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-destructive px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
          >
            {isCancelling && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{t("cancelModal.confirmBtn")}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
