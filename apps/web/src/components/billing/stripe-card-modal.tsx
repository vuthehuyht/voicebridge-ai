"use client";

import React, { useEffect, useMemo, useState } from "react";
import { CardElement, Elements, useElements, useStripe } from "@stripe/react-stripe-js";
import { type Stripe, loadStripe } from "@stripe/stripe-js";
import { AlertTriangle, CreditCard, Loader2, ShieldCheck, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";

const stripePromiseCache = new Map<string, Promise<Stripe | null>>();

function getStripePromise(publishableKey: string): Promise<Stripe | null> {
  const existing = stripePromiseCache.get(publishableKey);
  if (existing) {
    return existing;
  }
  const created = loadStripe(publishableKey);
  stripePromiseCache.set(publishableKey, created);
  return created;
}

export function getStripePublishableKey(): string {
  return (process.env.NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY ?? "").trim();
}

export interface StripeCardModalProps {
  isOpen: boolean;
  clientSecret: string | null;
  publishableKey?: string;
  onClose: () => void;
  onConfirmed: (paymentMethodId: string) => Promise<void> | void;
}

interface CardSetupFormProps {
  clientSecret: string;
  onClose: () => void;
  onConfirmed: (paymentMethodId: string) => Promise<void> | void;
}

function CardSetupForm({ clientSecret, onClose, onConfirmed }: CardSetupFormProps) {
  const t = useDomainTranslator(billingMessages);
  const stripe = useStripe();
  const elements = useElements();
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (!stripe || !elements || isSubmitting) {
      return;
    }

    const cardElement = elements.getElement(CardElement);
    if (!cardElement) {
      setErrorMessage(t("stripeModal.notReadyError"));
      return;
    }

    setIsSubmitting(true);
    setErrorMessage(null);
    try {
      const result = await stripe.confirmCardSetup(clientSecret, {
        payment_method: {
          card: cardElement,
        },
      });

      if (result.error) {
        setErrorMessage(result.error.message || t("stripeModal.verifyError"));
        return;
      }

      const rawPm = result.setupIntent?.payment_method;
      const paymentMethodId = typeof rawPm === "string" ? rawPm : rawPm?.id;
      if (!paymentMethodId) {
        setErrorMessage(t("stripeModal.missingPmError"));
        return;
      }

      await onConfirmed(paymentMethodId);
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("stripeModal.saveError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="mt-4 space-y-4">
      <div className="space-y-2">
        <label className="block text-xs font-semibold text-foreground">
          {t("stripeModal.cardInputLabel")}
        </label>
        <div className="rounded-xl border border-border bg-background px-3.5 py-3 focus-within:border-indigo-500 focus-within:ring-2 focus-within:ring-indigo-500/15">
          <CardElement
            options={{
              hidePostalCode: true,
              style: {
                base: {
                  fontSize: "14px",
                  color: "#0f172a",
                  "::placeholder": {
                    color: "#94a3b8",
                  },
                },
                invalid: {
                  color: "#dc2626",
                },
              },
            }}
          />
        </div>
        <p className="inline-flex items-center gap-1.5 text-[11px] text-muted-foreground">
          <ShieldCheck className="h-3.5 w-3.5 shrink-0 text-emerald-600" />
          <span>{t("stripeModal.pciNote")}</span>
        </p>
      </div>

      {errorMessage && (
        <p
          role="alert"
          className="rounded-xl bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
        >
          {errorMessage}
        </p>
      )}

      <div className="flex items-center justify-end gap-2 pt-1">
        <button
          type="button"
          onClick={onClose}
          disabled={isSubmitting}
          className="h-9 rounded-lg border border-border bg-background px-4 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
        >
          {t("stripeModal.cancelBtn")}
        </button>
        <button
          type="submit"
          disabled={!stripe || !elements || isSubmitting}
          className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
        >
          {isSubmitting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
          <span>{isSubmitting ? t("stripeModal.verifyingBtn") : t("stripeModal.saveBtn")}</span>
        </button>
      </div>
    </form>
  );
}

export function StripeCardModal({
  isOpen,
  clientSecret,
  publishableKey,
  onClose,
  onConfirmed,
}: StripeCardModalProps) {
  const t = useDomainTranslator(billingMessages);
  const effectiveKey = (publishableKey ?? getStripePublishableKey()).trim();

  const stripePromise = useMemo(
    () => (effectiveKey ? getStripePromise(effectiveKey) : null),
    [effectiveKey]
  );

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen || !clientSecret) {
    return null;
  }

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="stripe-card-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
              <CreditCard className="h-4 w-4" />
            </div>
            <div>
              <h3 id="stripe-card-modal-title" className="text-base font-bold text-foreground">
                {t("stripeModal.title")}
              </h3>
              <p className="text-xs text-muted-foreground">{t("stripeModal.subtitle")}</p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("stripeModal.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        {!stripePromise ? (
          <div className="mt-4 space-y-4">
            <div
              role="alert"
              className="flex items-start gap-2.5 rounded-xl border border-amber-300/60 bg-amber-50 p-3.5 text-xs text-amber-900"
            >
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
              <p>
                {t("stripeModal.missingKeyPrefix")}
                <code className="font-mono">NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY</code>
                {t("stripeModal.missingKeySuffix")}
              </p>
            </div>
            <div className="flex justify-end">
              <button
                type="button"
                onClick={onClose}
                className="h-9 rounded-lg border border-border bg-background px-4 text-xs font-semibold text-foreground hover:bg-muted"
              >
                {t("stripeModal.closeBtn")}
              </button>
            </div>
          </div>
        ) : (
          <Elements stripe={stripePromise} options={{ clientSecret }}>
            <CardSetupForm
              clientSecret={clientSecret}
              onClose={onClose}
              onConfirmed={onConfirmed}
            />
          </Elements>
        )}
      </div>
    </div>
  );
}
