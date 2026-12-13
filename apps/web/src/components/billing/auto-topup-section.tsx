"use client";

import React, { useEffect, useState } from "react";
import { CreditCard, Loader2, Lock, Trash2 } from "lucide-react";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import {
  type PaymentMethodItem,
  type WalletDetail,
  confirmPaymentMethod,
  createPaymentMethodSetupIntent,
  deletePaymentMethod,
  getMyWallet,
  listPaymentMethods,
  updateAutoTopup,
} from "@/lib/wallet-api";
import { type BillingFeedback, billingText, billingApiError } from "./billing-feedback";
import { StripeCardModal } from "./stripe-card-modal";

const MIN_AUTO_TOPUP_THRESHOLD_CREDITS = 100;
const DEFAULT_AUTO_TOPUP_THRESHOLD_CREDITS = 500;

interface AutoTopupSectionProps {
  walletDetail: WalletDetail | null;
  /** BUSINESS+ entitlement; below it only the upsell copy is shown and no cards are fetched. */
  isAllowed: boolean;
  onWalletChange: (wallet: WalletDetail) => void;
  feedback: BillingFeedback;
}

export function AutoTopupSection({
  walletDetail,
  isAllowed,
  onWalletChange,
  feedback,
}: AutoTopupSectionProps) {
  const t = useDomainTranslator(billingMessages);
  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <CreditCard className="h-4 w-4 text-indigo-600" />
          <h2 className="text-base font-bold text-foreground">{t("autoTopup.title")}</h2>
        </div>
        {!isAllowed && (
          <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-700">
            <Lock className="h-3 w-3" />
            {t("autoTopup.unlockBadge")}
          </span>
        )}
      </div>

      {isAllowed ? (
        <AutoTopupSettings
          walletDetail={walletDetail}
          onWalletChange={onWalletChange}
          feedback={feedback}
        />
      ) : (
        <p className="mt-2 text-xs text-muted-foreground">{t("autoTopup.upsellDesc")}</p>
      )}
    </section>
  );
}

function AutoTopupSettings({
  walletDetail,
  onWalletChange,
  feedback,
}: Omit<AutoTopupSectionProps, "isAllowed">) {
  const t = useDomainTranslator(billingMessages);
  const [paymentMethods, setPaymentMethods] = useState<PaymentMethodItem[]>([]);
  const [isLoadingCards, setIsLoadingCards] = useState(false);
  const [isCardActionBusy, setIsCardActionBusy] = useState(false);
  const [activeSetupClientSecret, setActiveSetupClientSecret] = useState<string | null>(null);
  const [threshold, setThreshold] = useState(() =>
    walletDetail?.autoTopupThresholdCredits
      ? String(
          parseDecimalNumber(
            walletDetail.autoTopupThresholdCredits,
            DEFAULT_AUTO_TOPUP_THRESHOLD_CREDITS
          )
        )
      : String(DEFAULT_AUTO_TOPUP_THRESHOLD_CREDITS)
  );
  const [packCode, setPackCode] = useState(walletDetail?.autoTopupPackCode || "PACK_S");
  const [isSaving, setIsSaving] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const loadCards = async () => {
      setIsLoadingCards(true);
      try {
        const res = await listPaymentMethods();
        if (!cancelled) {
          setPaymentMethods(res.items);
        }
      } catch {
        // Non-fatal: host may not have saved any cards yet.
      } finally {
        if (!cancelled) {
          setIsLoadingCards(false);
        }
      }
    };
    void loadCards();
    return () => {
      cancelled = true;
    };
  }, []);

  const finalizePaymentMethod = async (paymentMethodId: string) => {
    const saved = await confirmPaymentMethod(paymentMethodId);
    setPaymentMethods((prev) => [
      saved,
      ...prev.filter((item) => item.id !== saved.id).map((item) => ({ ...item, isDefault: false })),
    ]);
    onWalletChange(await getMyWallet());
    setActiveSetupClientSecret(null);
    feedback.showStatus(
      billingText("autoTopup.cardSavedStatus", {
        brand: saved.brand.toUpperCase(),
        last4: saved.last4,
      })
    );
  };

  const handleAddStripeCard = async () => {
    setIsCardActionBusy(true);
    feedback.clear();
    try {
      const intent = await createPaymentMethodSetupIntent();
      // Auto-confirm synthetic pm_mock_* handles only when running against offline MockStripeClient.
      if (!intent.setupIntentId.startsWith("seti_mock_")) {
        setActiveSetupClientSecret(intent.clientSecret);
        return;
      }
      await finalizePaymentMethod(`pm_mock_${intent.setupIntentId.slice(-8)}`);
    } catch (error) {
      feedback.showError(billingApiError(error, "autoTopup.linkCardError"));
    } finally {
      setIsCardActionBusy(false);
    }
  };

  const handleDeleteCard = async (pmId: string) => {
    setIsCardActionBusy(true);
    feedback.clear();
    try {
      await deletePaymentMethod(pmId);
      setPaymentMethods((prev) => prev.filter((item) => item.id !== pmId));
      onWalletChange(await getMyWallet());
      feedback.showStatus(billingText("autoTopup.cardDeletedStatus"));
    } catch (error) {
      feedback.showError(billingApiError(error, "autoTopup.deleteCardError"));
    } finally {
      setIsCardActionBusy(false);
    }
  };

  const handleSave = async (nextEnabled: boolean) => {
    const parsedThreshold = Number(threshold);
    if (
      nextEnabled &&
      (!Number.isFinite(parsedThreshold) || parsedThreshold < MIN_AUTO_TOPUP_THRESHOLD_CREDITS)
    ) {
      feedback.showError(billingText("autoTopup.thresholdError"));
      return;
    }
    setIsSaving(true);
    feedback.clear();
    try {
      const updated = await updateAutoTopup({
        enabled: nextEnabled,
        thresholdCredits: Number.isFinite(parsedThreshold) ? parsedThreshold.toFixed(2) : "500.00",
        packCode,
      });
      onWalletChange(updated);
      feedback.showStatus(
        updated.autoTopupEnabled
          ? billingText("autoTopup.enabledStatus", {
              packCode: updated.autoTopupPackCode ?? packCode,
              threshold: formatCredits(parseDecimalNumber(updated.autoTopupThresholdCredits)),
            })
          : billingText("autoTopup.disabledStatus")
      );
    } catch (error) {
      feedback.showError(billingApiError(error, "autoTopup.saveError"));
    } finally {
      setIsSaving(false);
    }
  };

  const isEnabled = Boolean(walletDetail?.autoTopupEnabled);

  return (
    <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-2">
      {/* Saved Cards List */}
      <div className="space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            {t("autoTopup.savedCardsTitle")}
          </h3>
          <button
            type="button"
            disabled={isCardActionBusy}
            onClick={() => void handleAddStripeCard()}
            className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-60"
          >
            {isCardActionBusy && <Loader2 className="h-3 w-3 animate-spin" />}
            <span>{t("autoTopup.addCardBtn")}</span>
          </button>
        </div>

        {isLoadingCards ? (
          <p className="text-xs text-muted-foreground">{t("autoTopup.loadingCards")}</p>
        ) : paymentMethods.length === 0 ? (
          <p className="rounded-xl border border-dashed border-border p-4 text-xs text-muted-foreground">
            {t("autoTopup.noCards")}
          </p>
        ) : (
          <ul className="space-y-2">
            {paymentMethods.map((pm) => (
              <li
                key={pm.id}
                className="flex items-center justify-between rounded-xl border border-border px-4 py-3 text-xs"
              >
                <div>
                  <p className="font-semibold text-foreground">
                    {pm.brand.toUpperCase()} •••• {pm.last4}
                    {pm.isDefault && (
                      <span className="ml-2 rounded bg-emerald-50 px-1.5 py-0.5 text-[10px] font-bold text-emerald-700">
                        {t("autoTopup.defaultBadge")}
                      </span>
                    )}
                  </p>
                  <p className="text-[11px] text-muted-foreground">
                    {t("autoTopup.cardExpiry", {
                      month: String(pm.expMonth).padStart(2, "0"),
                      year: pm.expYear,
                    })}
                  </p>
                </div>
                <button
                  type="button"
                  aria-label={t("autoTopup.deleteCardAria", { last4: pm.last4 })}
                  disabled={isCardActionBusy}
                  onClick={() => void handleDeleteCard(pm.id)}
                  className="rounded-lg p-1.5 text-muted-foreground hover:bg-destructive/10 hover:text-destructive"
                >
                  <Trash2 className="h-4 w-4" />
                </button>
              </li>
            ))}
          </ul>
        )}
      </div>

      {/* Auto Top-up Configuration */}
      <div className="space-y-3 rounded-xl border border-border bg-muted/30 p-4">
        <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
          {t("autoTopup.configTitle")}
        </h3>
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <label className="space-y-1 text-xs">
            <span className="font-semibold text-foreground">{t("autoTopup.thresholdLabel")}</span>
            <input
              type="number"
              min={MIN_AUTO_TOPUP_THRESHOLD_CREDITS}
              step={50}
              value={threshold}
              onChange={(e) => setThreshold(e.target.value)}
              className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground"
            />
          </label>
          <label className="space-y-1 text-xs">
            <span className="font-semibold text-foreground">{t("autoTopup.packLabel")}</span>
            <select
              value={packCode}
              onChange={(e) => setPackCode(e.target.value)}
              className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground"
            >
              <option value="PACK_S">Starter Pack ($10)</option>
              <option value="PACK_M">Growth Pack ($30)</option>
              <option value="PACK_L">Scale Pack ($100)</option>
            </select>
          </label>
        </div>
        <div className="flex items-center justify-between pt-1">
          <span className="text-xs text-muted-foreground">
            {t("autoTopup.statusPrefix")}{" "}
            <strong className="text-foreground">
              {isEnabled ? t("autoTopup.statusOn") : t("autoTopup.statusOff")}
            </strong>
          </span>
          <button
            type="button"
            disabled={isSaving}
            onClick={() => void handleSave(!isEnabled)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {isSaving && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{isEnabled ? t("autoTopup.disableBtn") : t("autoTopup.enableBtn")}</span>
          </button>
        </div>
      </div>

      <StripeCardModal
        isOpen={Boolean(activeSetupClientSecret)}
        clientSecret={activeSetupClientSecret}
        onClose={() => setActiveSetupClientSecret(null)}
        onConfirmed={finalizePaymentMethod}
      />
    </div>
  );
}
