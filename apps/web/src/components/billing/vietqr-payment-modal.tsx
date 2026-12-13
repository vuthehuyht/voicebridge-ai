"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { Check, CheckCircle2, Clock, Copy, Loader2, QrCode, RefreshCw, X } from "lucide-react";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import type { SubscriptionCheckoutResponse } from "@/lib/plan-api";
import { formatCredits, formatCurrency, parseDecimalNumber } from "@/lib/utils";
import { getWalletTransactionStatus, type WalletCheckoutResponse } from "@/lib/wallet-api";

export type VietQrCheckoutSession = SubscriptionCheckoutResponse | WalletCheckoutResponse;

interface VietQrPaymentModalProps {
  session: VietQrCheckoutSession | null;
  onClose: () => void;
  onPaid: () => void;
  onRegenerate?: () => void;
  isRegenerating?: boolean;
}

const POLL_INTERVAL_MS = 3000;

function formatCountdown(remainingMs: number): string {
  const totalSec = Math.max(0, Math.floor(remainingMs / 1000));
  const mins = Math.floor(totalSec / 60);
  const secs = totalSec % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function VietQrPaymentModal({
  session,
  onClose,
  onPaid,
  onRegenerate,
  isRegenerating = false,
}: VietQrPaymentModalProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const [status, setStatus] = useState<"PENDING" | "SUCCEEDED" | "EXPIRED">("PENDING");
  const [remainingMs, setRemainingMs] = useState<number>(15 * 60 * 1000);
  const [copiedField, setCopiedField] = useState<string | null>(null);

  const onPaidRef = useRef(onPaid);
  onPaidRef.current = onPaid;
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;
  const paidNotifiedRef = useRef(false);
  const copyResetTimerRef = useRef<number | null>(null);

  const txId = session?.txCode || session?.transactionId || "";

  useEffect(() => {
    if (!session) {
      return;
    }
    paidNotifiedRef.current = false;
    setStatus("PENDING");
    const expiresMs = session.expiresAt ? new Date(session.expiresAt).getTime() : Date.now() + 15 * 60 * 1000;
    // Display only: the server decides when the QR expired (a payment confirmed in the last
    // seconds, or a client clock running ahead, must never show "expired").
    const updateRemaining = () => {
      setRemainingMs(Math.max(0, expiresMs - Date.now()));
    };
    updateRemaining();
    const timer = window.setInterval(updateRemaining, 1000);
    return () => window.clearInterval(timer);
  }, [session]);

  useEffect(() => {
    if (!session) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.stopPropagation();
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [session]);

  // Keep polling after the server reports EXPIRED: a transfer that lands shortly after
  // expiry is still credited automatically (late-payment grace), and the modal should say so.
  useEffect(() => {
    if (!session || !txId || status === "SUCCEEDED") {
      return;
    }
    let cancelled = false;
    const poll = async () => {
      try {
        const res = await getWalletTransactionStatus(txId);
        if (cancelled) return;
        if (res.status === "SUCCEEDED") {
          setStatus("SUCCEEDED");
          if (!paidNotifiedRef.current) {
            paidNotifiedRef.current = true;
            onPaidRef.current();
          }
        } else if (res.status === "EXPIRED" || res.status === "PENDING") {
          setStatus(res.status);
        }
      } catch {
        // Transient polling errors are retried on the next 3-second tick.
      }
    };
    const intervalId = window.setInterval(() => {
      void poll();
    }, POLL_INTERVAL_MS);
    return () => {
      cancelled = true;
      window.clearInterval(intervalId);
    };
  }, [session, txId, status]);

  useEffect(
    () => () => {
      if (copyResetTimerRef.current !== null) {
        window.clearTimeout(copyResetTimerRef.current);
      }
    },
    []
  );

  const handleCopy = useCallback(async (field: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value);
      setCopiedField(field);
      if (copyResetTimerRef.current !== null) {
        window.clearTimeout(copyResetTimerRef.current);
      }
      copyResetTimerRef.current = window.setTimeout(() => setCopiedField(null), 2000);
    } catch {
      // Clipboard API may be unavailable in restricted contexts.
    }
  }, []);

  if (!session) {
    return null;
  }

  const amountVndFormatted =
    typeof session.amountVnd === "number"
      ? locale === "en"
        ? `${session.amountVnd.toLocaleString("en-US")} VND`
        : formatCurrency(session.amountVnd, "VND")
      : "-";
  const rateFormatted =
    typeof session.exchangeRate === "number"
      ? session.exchangeRate.toLocaleString(locale === "en" ? "en-US" : "vi-VN")
      : "-";
  // Never show a made-up bank: the QR is only valid for the account the server returned.
  const bankDisplay =
    session.bankName && session.bankBin
      ? `${session.bankName} (${session.bankBin})`
      : session.bankName || session.bankBin || "-";
  const creditsDisplay = formatCredits(parseDecimalNumber(session.creditsGranted));

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("vietqrModal.ariaLabel")}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
              <QrCode className="h-5 w-5" />
            </span>
            <div>
              <h2 className="text-base font-bold text-foreground">{t("vietqrModal.title")}</h2>
              <p className="text-xs text-muted-foreground">{t("vietqrModal.subtitle")}</p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("vietqrModal.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {status === "SUCCEEDED" ? (
          <div className="mt-6 flex flex-col items-center rounded-xl border border-emerald-200 bg-emerald-50 p-6 text-center">
            <CheckCircle2 className="h-10 w-10 text-emerald-600" />
            <h3 className="mt-3 text-sm font-bold text-emerald-900">
              {t("vietqrModal.paidTitle")}
            </h3>
            <p className="mt-1 text-xs text-emerald-800">
              {t("vietqrModal.paidDesc", { credits: creditsDisplay })}
            </p>
            <button
              type="button"
              onClick={onClose}
              className="mt-4 rounded-lg bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
            >
              {t("vietqrModal.closeBtn")}
            </button>
          </div>
        ) : status === "EXPIRED" ? (
          <div className="mt-6 flex flex-col items-center rounded-xl border border-amber-200 bg-amber-50 p-6 text-center">
            <Clock className="h-10 w-10 text-amber-600" />
            <h3 className="mt-3 text-sm font-bold text-amber-900">
              {t("vietqrModal.expiredTitle")}
            </h3>
            <p className="mt-1 text-xs text-amber-800">{t("vietqrModal.expiredDesc")}</p>
            <div className="mt-4 flex items-center gap-2">
              {onRegenerate && (
                <button
                  type="button"
                  disabled={isRegenerating}
                  onClick={onRegenerate}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-indigo-600 px-4 py-2 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {isRegenerating ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <RefreshCw className="h-3.5 w-3.5" />
                  )}
                  <span>{t("vietqrModal.regenerateBtn")}</span>
                </button>
              )}
              <button
                type="button"
                onClick={onClose}
                className="rounded-lg border border-border bg-white px-4 py-2 text-xs font-semibold text-foreground hover:bg-muted"
              >
                {t("vietqrModal.closeBtn")}
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-4 space-y-4">
            {session.qrCodeDataUrl && (
              <div className="flex justify-center rounded-xl border border-border bg-white p-3">
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={session.qrCodeDataUrl}
                  alt={txId}
                  className="h-48 w-48 object-contain"
                />
              </div>
            )}

            <div className="space-y-2 rounded-xl border border-border bg-muted/30 p-3.5 text-xs">
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">{t("vietqrModal.bankLabel")}</span>
                <span className="font-semibold text-foreground">
                  {bankDisplay}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">{t("vietqrModal.accountLabel")}</span>
                <div className="flex items-center gap-1.5">
                  <span className="font-mono font-semibold text-foreground">
                    {session.accountNumber || "-"}
                  </span>
                  {session.accountNumber && (
                    <button
                      type="button"
                      onClick={() => void handleCopy("account", session.accountNumber || "")}
                      className="inline-flex items-center gap-1 rounded border border-border bg-white px-1.5 py-0.5 text-[10px] font-medium hover:bg-muted"
                    >
                      {copiedField === "account" ? (
                        <Check className="h-3 w-3 text-emerald-600" />
                      ) : (
                        <Copy className="h-3 w-3" />
                      )}
                      <span>
                        {copiedField === "account"
                          ? t("vietqrModal.copiedBtn")
                          : t("vietqrModal.copyBtn")}
                      </span>
                    </button>
                  )}
                </div>
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className="text-muted-foreground">{t("vietqrModal.holderLabel")}</span>
                <span className="font-semibold text-foreground">
                  {session.accountName || "-"}
                </span>
              </div>
              <div className="flex items-center justify-between gap-2 border-t border-border pt-2">
                <span className="text-muted-foreground">{t("vietqrModal.amountLabel")}</span>
                <span className="text-sm font-bold text-indigo-700 tabular-nums">
                  {amountVndFormatted}
                </span>
              </div>
              <p className="text-[11px] text-muted-foreground">
                {t("vietqrModal.rateNote", {
                  usd: parseDecimalNumber(session.amountUsd),
                  rate: rateFormatted,
                })}
              </p>
              <div className="flex items-center justify-between gap-2 border-t border-border pt-2">
                <span className="text-muted-foreground">{t("vietqrModal.contentLabel")}</span>
                <div className="flex items-center gap-1.5">
                  <span className="rounded bg-amber-100 px-2 py-0.5 font-mono text-xs font-bold text-amber-900">
                    {txId}
                  </span>
                  <button
                    type="button"
                    onClick={() => void handleCopy("txCode", txId)}
                    className="inline-flex items-center gap-1 rounded border border-border bg-white px-1.5 py-0.5 text-[10px] font-medium hover:bg-muted"
                  >
                    {copiedField === "txCode" ? (
                      <Check className="h-3 w-3 text-emerald-600" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    <span>
                      {copiedField === "txCode"
                        ? t("vietqrModal.copiedBtn")
                        : t("vietqrModal.copyBtn")}
                    </span>
                  </button>
                </div>
              </div>
            </div>

            <div className="flex items-center justify-between text-xs text-muted-foreground">
              <span className="inline-flex items-center gap-1.5">
                <Loader2 className="h-3.5 w-3.5 animate-spin text-indigo-600" />
                <span>{t("vietqrModal.waitingStatus")}</span>
              </span>
              <span className="font-mono font-semibold text-foreground tabular-nums">
                {t("vietqrModal.countdownLabel", { time: formatCountdown(remainingMs) })}
              </span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
