"use client";

import React, { useEffect, useRef, useState } from "react";
import { Coins, ExternalLink, Loader2, X } from "lucide-react";
import { PaymentMethodSelector } from "@/components/billing/payment-method-selector";
import { VietQrPaymentModal } from "@/components/billing/vietqr-payment-modal";
import { apiErrorMessage } from "@/lib/api-base";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import {
  type CreditPackCode,
  type CreditPackItem,
  type PaymentProvider,
  listCreditPacks,
} from "@/lib/plan-api";
import { openStripeCheckoutInNewTab } from "@/lib/stripe-checkout";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { createWalletTopupCheckout, type WalletCheckoutResponse } from "@/lib/wallet-api";

interface QuickTopupModalProps {
  isOpen: boolean;
  onClose: () => void;
}

export function QuickTopupModal({ isOpen, onClose }: QuickTopupModalProps) {
  const t = useDomainTranslator(roomsMessages);
  const [provider, setProvider] = useState<PaymentProvider>("STRIPE");
  const [packs, setPacks] = useState<CreditPackItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [busyPack, setBusyPack] = useState<string | null>(null);
  const [vietqrSession, setVietqrSession] = useState<WalletCheckoutResponse | null>(null);
  const [vietqrPackCode, setVietqrPackCode] = useState<string | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!isOpen) {
      setVietqrSession(null);
      setVietqrPackCode(null);
      return;
    }
    let cancelled = false;
    setIsLoading(true);
    setErrorMessage(null);
    void listCreditPacks()
      .then((res) => {
        if (!cancelled) {
          setPacks(Array.isArray(res?.packs) ? res.packs : []);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setErrorMessage(
            apiErrorMessage(
              err,
              translateFromDictionary(roomsMessages, getCurrentLocale(), "topup.loadError")
            )
          );
        }
      })
      .finally(() => {
        if (!cancelled) {
          setIsLoading(false);
        }
      });

    return () => {
      cancelled = true;
    };
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !vietqrSession) {
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [isOpen, vietqrSession]);

  if (!isOpen) {
    return null;
  }

  const handleCheckout = async (
    packCode: string,
    selectedProvider: PaymentProvider = provider
  ) => {
    if (busyPack) {
      return;
    }
    setBusyPack(packCode);
    setErrorMessage(null);
    try {
      const origin = typeof window !== "undefined" ? window.location.origin : "http://localhost:3000";
      const res = await createWalletTopupCheckout(packCode as CreditPackCode, {
        provider: selectedProvider,
        successUrl: `${origin}/dashboard/billing?topup=success`,
        cancelUrl: `${origin}/dashboard/billing?topup=cancel`,
      });
      if (selectedProvider === "VIETQR" || res.provider === "VIETQR") {
        setVietqrPackCode(packCode);
        setVietqrSession(res);
        return;
      }
      // Open Stripe Checkout in a new tab so the live Host Studio WebSocket & mic are never dropped.
      if (!res.checkoutUrl || !openStripeCheckoutInNewTab(res.checkoutUrl)) {
        setErrorMessage(t("topup.invalidUrl"));
        return;
      }
      onClose();
    } catch (err) {
      setErrorMessage(
        apiErrorMessage(err, t("topup.checkoutError"))
      );
    } finally {
      setBusyPack(null);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="quick-topup-title"
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="w-full max-w-lg rounded-2xl border border-border bg-card p-6 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-amber-100 text-amber-700">
              <Coins className="h-5 w-5" />
            </div>
            <div>
              <h2 id="quick-topup-title" className="text-base font-bold text-foreground">
                {t("topup.title")}
              </h2>
              <p className="text-xs text-muted-foreground">
                {t("topup.subtitle")}
              </p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("topup.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {errorMessage && (
          <div
            role="alert"
            className="mt-4 rounded-xl border border-destructive/30 bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
          >
            {errorMessage}
          </div>
        )}

        {isLoading ? (
          <div className="flex items-center justify-center gap-2 py-10 text-xs text-muted-foreground">
            <Loader2 className="h-4 w-4 animate-spin text-indigo-600" />
            <span>{t("topup.loading")}</span>
          </div>
        ) : (
          <div className="mt-4 space-y-3">
            <div className="flex justify-end">
              <PaymentMethodSelector
                value={provider}
                onChange={setProvider}
                disabled={busyPack !== null}
              />
            </div>
            <div className="grid gap-3">
              {packs.map((pack) => (
              <div
                key={pack.code}
                className="flex items-center justify-between gap-3 rounded-xl border border-border bg-muted/30 px-4 py-3"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-sm font-bold text-foreground">{pack.name}</span>
                    {pack.bonusPct > 0 && (
                      <span className="rounded-full bg-emerald-100 px-2 py-0.5 text-[10px] font-bold text-emerald-700">
                        {t("topup.bonusBadge", { bonusPct: pack.bonusPct })}
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-xs text-muted-foreground">
                    {t("topup.receivePrefix")}{" "}
                    <strong className="text-foreground">
                      {formatCredits(parseDecimalNumber(pack.totalCredits))}
                    </strong>{" "}
                    (${pack.priceUsd})
                  </p>
                </div>
                <button
                  type="button"
                  disabled={busyPack !== null}
                  onClick={() => void handleCheckout(pack.code)}
                  className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-indigo-700 disabled:opacity-50"
                >
                  {busyPack === pack.code ? (
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  ) : (
                    <ExternalLink className="h-3.5 w-3.5" />
                  )}
                  <span>{t("topup.topupNow")}</span>
                </button>
              </div>
            ))}
            </div>
          </div>
        )}
      </div>

      <VietQrPaymentModal
        session={vietqrSession}
        onClose={() => {
          setVietqrSession(null);
          setVietqrPackCode(null);
        }}
        onPaid={() => {
          // Keep VietQrPaymentModal open on its confirmation view; host closes when ready.
        }}
        onRegenerate={
          vietqrPackCode ? () => void handleCheckout(vietqrPackCode, "VIETQR") : undefined
        }
        isRegenerating={vietqrPackCode !== null && busyPack === vietqrPackCode}
      />
    </div>
  );
}
