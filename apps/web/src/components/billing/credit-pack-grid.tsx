"use client";

import React, { useState } from "react";
import { Loader2, Sparkles } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { CreditPackListResponse, PaymentProvider } from "@/lib/plan-api";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import {
  checkoutPromoCode,
  createWalletTopupCheckout,
  findPromoPreviewItem,
  type StripePromoPreviewResponse,
  type WalletCheckoutResponse,
} from "@/lib/wallet-api";
import type { BillingFeedback } from "./billing-feedback";
import { PaymentMethodSelector } from "./payment-method-selector";
import { PromoPriceTag } from "./promo-price-tag";
import { StripeDiscountInput } from "./stripe-discount-input";
import { VietQrPaymentModal } from "./vietqr-payment-modal";

interface CreditPackGridProps {
  creditPacks: CreditPackListResponse;
  onBillingRefresh?: () => void;
  feedback: BillingFeedback;
}

/** The fixed Stripe & VietQR Checkout credit packs, priced with the Host's plan top-up bonus. */
export function CreditPackGrid({
  creditPacks,
  onBillingRefresh,
  feedback,
}: CreditPackGridProps) {
  const t = useDomainTranslator(billingMessages);
  const [provider, setProvider] = useState<PaymentProvider>("STRIPE");
  const [appliedPromo, setAppliedPromo] = useState<StripePromoPreviewResponse | null>(null);
  const [checkoutTarget, setCheckoutTarget] = useState<string | null>(null);
  const [vietqrSession, setVietqrSession] = useState<WalletCheckoutResponse | null>(null);
  const [vietqrPack, setVietqrPack] = useState<{ code: string; name: string } | null>(null);

  // Only packs the preview marked eligible carry the code; others check out at full price.
  const checkoutWithOptionalPromo = (packCode: string) => {
    const promoCode = checkoutPromoCode(appliedPromo, packCode);
    return promoCode
      ? createWalletTopupCheckout(packCode, { promoCode })
      : createWalletTopupCheckout(packCode);
  };

  const handlePackCheckout = async (
    packCode: string,
    packName: string,
    selectedProvider: PaymentProvider = provider
  ) => {
    setCheckoutTarget(packCode);
    feedback.clear();
    try {
      const session =
        selectedProvider === "VIETQR"
          ? await createWalletTopupCheckout(packCode, { provider: "VIETQR" })
          : await checkoutWithOptionalPromo(packCode);
      if (selectedProvider === "VIETQR" || session.provider === "VIETQR") {
        setVietqrPack({ code: packCode, name: packName });
        setVietqrSession(session);
        return;
      }
      feedback.showStatus(
        t("packGrid.checkoutCreated", {
          packName,
          credits: formatCredits(parseDecimalNumber(session.creditsGranted)),
        })
      );
      if (session.checkoutUrl) {
        redirectToStripeCheckout(session.checkoutUrl);
      }
    } catch (error) {
      feedback.showError(apiErrorMessage(error, t("packGrid.checkoutError")));
    } finally {
      setCheckoutTarget(null);
    }
  };

  return (
    <section className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-indigo-600" />
          <h2 className="text-base font-bold text-foreground">
            {t("packGrid.title", {
              planCode: creditPacks.planCode,
              bonusPct: creditPacks.topupBonusPct,
            })}
          </h2>
        </div>
        <PaymentMethodSelector
          value={provider}
          onChange={(nextProvider) => {
            setProvider(nextProvider);
            if (nextProvider !== "STRIPE") {
              setAppliedPromo(null);
            }
          }}
          disabled={checkoutTarget !== null}
        />
      </div>

      {provider === "STRIPE" && (
        <StripeDiscountInput
          itemType="TOPUP"
          appliedPromo={appliedPromo}
          onApply={setAppliedPromo}
          onClear={() => setAppliedPromo(null)}
          disabled={checkoutTarget !== null}
        />
      )}

      <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
        {creditPacks.packs.map((pack) => {
          const bonusNum = parseDecimalNumber(pack.bonusCredits);
          return (
            <div
              key={pack.code}
              className="flex flex-col justify-between rounded-2xl border border-border bg-card p-5 shadow-sm"
            >
              <div>
                <div className="flex items-center justify-between">
                  <h3 className="text-sm font-bold text-foreground">{pack.name}</h3>
                  <span className="rounded-lg bg-indigo-50 px-2.5 py-1 text-xs font-bold text-indigo-700">
                    ${parseDecimalNumber(pack.priceUsd)}
                  </span>
                </div>
                <p className="mt-3 text-2xl font-bold text-foreground tabular-nums">
                  {formatCredits(parseDecimalNumber(pack.totalCredits))}
                </p>
                <p className="mt-1 text-xs text-muted-foreground">
                  {t("packGrid.basePrefix")} {formatCredits(parseDecimalNumber(pack.baseCredits))}
                  {bonusNum > 0 && (
                    <span className="ml-1 font-semibold text-emerald-700">
                      + {formatCredits(bonusNum)} bonus (+{pack.bonusPct}%)
                    </span>
                  )}
                </p>
                <PromoPriceTag item={findPromoPreviewItem(appliedPromo, pack.code)} />
              </div>

              <button
                type="button"
                disabled={checkoutTarget !== null}
                onClick={() => void handlePackCheckout(pack.code, pack.name)}
                className="mt-5 inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 text-xs font-semibold text-white transition-colors hover:bg-indigo-700 disabled:opacity-60"
              >
                {checkoutTarget === pack.code && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>{t("packGrid.buyBtn", { packName: pack.name })}</span>
              </button>
            </div>
          );
        })}
      </div>

      <VietQrPaymentModal
        session={vietqrSession}
        onClose={() => {
          setVietqrSession(null);
          setVietqrPack(null);
        }}
        onPaid={() => {
          onBillingRefresh?.();
        }}
        onRegenerate={
          vietqrPack
            ? () => void handlePackCheckout(vietqrPack.code, vietqrPack.name, "VIETQR")
            : undefined
        }
        isRegenerating={vietqrPack !== null && checkoutTarget === vietqrPack.code}
      />
    </section>
  );
}
