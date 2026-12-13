"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertTriangle, ArrowLeft, Loader2, RefreshCw } from "lucide-react";
import { ApiError } from "@/lib/api-base";
import { billingMessages, type BillingMessageKey } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import {
  type BillingFeedback,
  type LocalizedText,
  billingApiError,
  billingText,
} from "@/components/billing/billing-feedback";
import { BillingTabBar, type BillingTab } from "@/components/billing/billing-tab-bar";
import { CreditPacksTab } from "@/components/billing/credit-packs-tab";
import { PlansTab } from "@/components/billing/plans-tab";
import { TopupHistoryTab } from "@/components/billing/topup-history-tab";
import { UsageHistoryTab } from "@/components/billing/usage-history-tab";
import {
  SUBSCRIPTION_STATUS,
  type CreditPackListResponse,
  type PlanItem,
  type SubscriptionDetail,
  getMySubscription,
  listCreditPacks,
  listPlans,
} from "@/lib/plan-api";
import { sortCreditPacksByOrder, sortPlansByOrder } from "@/lib/plan-display";
import { type UserMe, getMe } from "@/lib/user-api";
import { formatDate } from "@/lib/utils";
import { type WalletDetail, cancelStripeCheckout, getMyWallet } from "@/lib/wallet-api";

const FOCUS_REFRESH_MIN_INTERVAL_MS = 10_000;

const CHECKOUT_RETURN_KEYS: Record<string, BillingMessageKey> = {
  success: "page.checkoutSuccess",
  cancel: "page.checkoutCancel",
};

/** Error banner for the first failed initial-load request, translated at display time. */
function loadErrorMessage(results: PromiseSettledResult<unknown>[]): LocalizedText | null {
  const reasons = results.flatMap((res) => (res.status === "rejected" ? [res.reason] : []));
  if (reasons.length === 0) {
    return null;
  }
  const firstApiError = reasons.find((err): err is ApiError => err instanceof ApiError);
  return billingApiError(firstApiError ?? reasons[0], "page.loadError");
}

function settledValue<T>(res: PromiseSettledResult<T>): T | null {
  return res.status === "fulfilled" ? res.value : null;
}

export default function BillingPage() {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const [activeTab, setActiveTab] = useState<BillingTab>("plans");
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [subscription, setSubscription] = useState<SubscriptionDetail | null>(null);
  const [creditPacks, setCreditPacks] = useState<CreditPackListResponse | null>(null);
  const [me, setMe] = useState<UserMe | null>(null);
  const [walletDetail, setWalletDetail] = useState<WalletDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  // Banners hold LocalizedText, not translated strings, so they follow later locale switches.
  const [errorMessage, setErrorMessage] = useState<LocalizedText | null>(null);
  const [statusMessage, setStatusMessage] = useState<LocalizedText | null>(null);
  // `silent` reloads keep the tabs mounted (no full-page spinner), so an open VietQR modal
  // survives the refresh that follows its payment confirmation.
  const [reload, setReload] = useState({ nonce: 0, silent: false });
  const reloadNonce = reload.nonce;
  const lastSilentRefreshRef = useRef(0);

  const feedback = useMemo<BillingFeedback>(
    () => ({
      // Wrapped: a bare function passed to a state setter would run as an updater.
      showError: (message) => setErrorMessage(() => message),
      showStatus: (message) => setStatusMessage(() => message),
      clear: () => {
        setErrorMessage(null);
        setStatusMessage(null);
      },
      clearError: () => setErrorMessage(null),
    }),
    []
  );

  const handleRetryLoad = useCallback(() => {
    setReload((prev) => ({ nonce: prev.nonce + 1, silent: false }));
  }, []);

  const refreshBillingSilently = useCallback(() => {
    lastSilentRefreshRef.current = Date.now();
    setReload((prev) => ({ nonce: prev.nonce + 1, silent: true }));
  }, []);

  // A bank transfer can be confirmed after the Host closed the VietQR modal (typically while
  // they were in their banking app), so refresh balances when the page is shown again.
  useEffect(() => {
    const handleReturn = () => {
      if (document.visibilityState !== "visible") {
        return;
      }
      if (Date.now() - lastSilentRefreshRef.current < FOCUS_REFRESH_MIN_INTERVAL_MS) {
        return;
      }
      refreshBillingSilently();
    };
    window.addEventListener("focus", handleReturn);
    document.addEventListener("visibilitychange", handleReturn);
    return () => {
      window.removeEventListener("focus", handleReturn);
      document.removeEventListener("visibilitychange", handleReturn);
    };
  }, [refreshBillingSilently]);

  // Read Stripe redirect query params (?checkout=success|cancel, ?topup=cancel, &tx=) once on mount.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const checkoutState = params.get("checkout");
    const messageKey = checkoutState ? CHECKOUT_RETURN_KEYS[checkoutState] : undefined;
    if (messageKey) {
      setStatusMessage(() => billingText(messageKey));
    }
    // The backend tags every Stripe cancel URL with tx: release that checkout now instead of
    // letting it hold a promo slot until its TTL. Best effort, the page works without it.
    const cancelledTx = params.get("tx");
    const cancelled = checkoutState === "cancel" || params.get("topup") === "cancel";
    if (cancelled && cancelledTx) {
      cancelStripeCheckout(cancelledTx).catch(() => undefined);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadBillingData = async () => {
      if (!reload.silent) {
        setIsLoading(true);
        setErrorMessage(null);
      }

      const [plansRes, subRes, packsRes, meRes, walletRes] = await Promise.allSettled([
        listPlans(),
        getMySubscription(),
        listCreditPacks(),
        getMe(),
        getMyWallet(),
      ]);
      if (cancelled) {
        return;
      }

      const packs = settledValue(packsRes);
      setPlans(sortPlansByOrder(settledValue(plansRes)?.plans ?? []));
      setSubscription(settledValue(subRes));
      setCreditPacks(packs ? { ...packs, packs: sortCreditPacksByOrder(packs.packs) } : null);
      setMe(settledValue(meRes));
      setWalletDetail(settledValue(walletRes));
      // A wallet-detail failure is not reported: the Packs tab falls back to the /me wallet.
      const loadError = loadErrorMessage([plansRes, subRes, packsRes, meRes]);
      // A background refresh must not wipe an error the Host has not read yet.
      if (!reload.silent || loadError) {
        setErrorMessage(() => loadError);
      }
      setIsLoading(false);
    };

    void loadBillingData();
    return () => {
      cancelled = true;
    };
  }, [reload]);

  if (isLoading) {
    return (
      <div className="flex min-h-[320px] items-center justify-center">
        <div className="inline-flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin text-primary" />
          <span>{t("page.loading")}</span>
        </div>
      </div>
    );
  }

  const pastDueSinceFormatted = formatDate(subscription?.pastDueSince, locale);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>{t("page.backToDashboard")}</span>
          </Link>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-foreground">
            {t("page.title")}
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">{t("page.subtitle")}</p>
        </div>

        <BillingTabBar activeTab={activeTab} onChange={setActiveTab} />
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive"
        >
          <span>{errorMessage(locale)}</span>
          <button
            type="button"
            onClick={handleRetryLoad}
            className="inline-flex items-center gap-1.5 rounded-lg border border-destructive/30 bg-background px-3 py-1.5 text-xs font-semibold text-destructive hover:bg-destructive/5"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>{t("page.retryBtn")}</span>
          </button>
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800"
        >
          {statusMessage(locale)}
        </div>
      )}

      {subscription?.status === SUBSCRIPTION_STATUS.PAST_DUE && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-bold">{t("page.pastDueTitle")}</p>
            <p className="mt-0.5 text-amber-800">
              {t("page.pastDuePrefix", { planName: subscription.planName })}{" "}
              {pastDueSinceFormatted
                ? t("page.pastDueWithDate", { date: pastDueSinceFormatted })
                : t("page.pastDueNoDate")}{" "}
              {t("page.pastDueSuffix")}
            </p>
          </div>
        </div>
      )}

      {activeTab === "plans" && (
        <PlansTab
          plans={plans}
          subscription={subscription}
          onSubscriptionChange={setSubscription}
          onBillingRefresh={refreshBillingSilently}
          feedback={feedback}
        />
      )}

      {activeTab === "packs" && (
        <CreditPacksTab
          walletDetail={walletDetail}
          fallbackWallet={me?.wallet ?? null}
          creditPacks={creditPacks}
          entitlements={subscription?.entitlements ?? null}
          onWalletChange={setWalletDetail}
          onBillingRefresh={refreshBillingSilently}
          feedback={feedback}
        />
      )}

      {activeTab === "topup-history" && (
        <TopupHistoryTab
          allowVatInvoice={Boolean(subscription?.entitlements.allowVatInvoice)}
          reloadNonce={reloadNonce}
          feedback={feedback}
        />
      )}

      {activeTab === "usage-history" && (
        <UsageHistoryTab reloadNonce={reloadNonce} feedback={feedback} />
      )}
    </div>
  );
}
