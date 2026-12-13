"use client";

import React, { useCallback, useRef, useState } from "react";
import {
  PLAN_CODE,
  SUBSCRIPTION_STATUS,
  type PaymentProvider,
  type PlanItem,
  type SubscriptionCheckoutResponse,
  type SubscriptionDetail,
  cancelScheduledDowngrade,
  createSubscriptionCheckout,
  scheduleSubscriptionDowngrade,
} from "@/lib/plan-api";
import { billingMessages, type BillingMessageKey } from "@/lib/i18n/messages/billing";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { getStatusBadgeClass, planChangeErrorMessage } from "@/lib/plan-display";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { cn, formatDate, parseDecimalNumber } from "@/lib/utils";
import {
  checkoutPromoCode,
  findPromoPreviewItem,
  type StripePromoPreviewResponse,
} from "@/lib/wallet-api";
import { type BillingFeedback, billingText, billingApiError } from "./billing-feedback";
import { CancelSubscriptionModal } from "./cancel-subscription-modal";
import { PaymentMethodSelector } from "./payment-method-selector";
import { PlanCard, type PlanCardRelation, getPlanCardRelation } from "./plan-card";
import { StripeDiscountInput } from "./stripe-discount-input";
import { VietQrPaymentModal } from "./vietqr-payment-modal";

interface PlansTabProps {
  plans: PlanItem[];
  subscription: SubscriptionDetail | null;
  onSubscriptionChange: (subscription: SubscriptionDetail) => void;
  onBillingRefresh?: () => void;
  feedback: BillingFeedback;
}

function canCancel(subscription: SubscriptionDetail | null): boolean {
  return (
    subscription !== null &&
    subscription.planCode !== PLAN_CODE.FREE &&
    !subscription.cancelAtPeriodEnd &&
    (subscription.status === SUBSCRIPTION_STATUS.ACTIVE ||
      subscription.status === SUBSCRIPTION_STATUS.PAST_DUE)
  );
}

/** Marks the "keep current plan" request in the shared busy state; never a plan code. */
const KEEP_PLAN_TARGET = "__keep_current_plan__";

/**
 * How a lower paid plan is reached: an active Stripe plan schedules it for the next renewal,
 * an unpaid PAST_DUE plan may switch right away through checkout, anything else cannot.
 */
function downgradeRoute(
  subscription: SubscriptionDetail | null
): "schedule" | "checkout" | "unavailable" {
  if (subscription?.status === SUBSCRIPTION_STATUS.PAST_DUE) {
    return "checkout";
  }
  if (
    subscription?.status === SUBSCRIPTION_STATUS.ACTIVE &&
    subscription.paymentProvider === "STRIPE"
  ) {
    return "schedule";
  }
  return "unavailable";
}

function lockedDowngradeLabel(
  relation: PlanCardRelation,
  planCode: string,
  scheduledDowngradeCode: string | null,
  route: ReturnType<typeof downgradeRoute>,
  t: (key: BillingMessageKey) => string
): string | undefined {
  if (relation !== "downgrade") {
    return undefined;
  }
  if (planCode === scheduledDowngradeCode) {
    return t("plansTab.lockedScheduled");
  }
  return route === "unavailable" ? t("plansTab.lockedUnavailable") : undefined;
}

export function PlansTab({
  plans,
  subscription,
  onSubscriptionChange,
  onBillingRefresh,
  feedback,
}: PlansTabProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(billingMessages);
  const [provider, setProvider] = useState<PaymentProvider>("STRIPE");
  const [appliedPromo, setAppliedPromo] = useState<StripePromoPreviewResponse | null>(null);
  const [checkoutTarget, setCheckoutTarget] = useState<string | null>(null);
  const [vietqrSession, setVietqrSession] = useState<SubscriptionCheckoutResponse | null>(null);
  const [vietqrPlan, setVietqrPlan] = useState<PlanItem | null>(null);
  const [isCancelModalOpen, setIsCancelModalOpen] = useState(false);
  const cancelTriggerRef = useRef<HTMLButtonElement | null>(null);

  const closeCancelModal = useCallback(() => {
    setIsCancelModalOpen(false);
    cancelTriggerRef.current?.focus();
  }, []);

  const handleCancelled = (updated: SubscriptionDetail) => {
    onSubscriptionChange(updated);
    closeCancelModal();
    feedback.showStatus(billingText("plansTab.cancelSuccess"));
  };

  const handlePlanDowngrade = async (plan: PlanItem) => {
    setCheckoutTarget(plan.code);
    feedback.clear();
    try {
      onSubscriptionChange(await scheduleSubscriptionDowngrade(plan.code));
      feedback.showStatus(billingText("plansTab.downgradeSuccess", { planName: plan.name }));
    } catch (error) {
      feedback.showError(billingApiError(error, "plansTab.downgradeError", planChangeErrorMessage));
    } finally {
      setCheckoutTarget(null);
    }
  };

  const handleKeepCurrentPlan = async () => {
    setCheckoutTarget(KEEP_PLAN_TARGET);
    feedback.clear();
    try {
      onSubscriptionChange(await cancelScheduledDowngrade());
      feedback.showStatus(billingText("plansTab.keepSuccess"));
    } catch (error) {
      feedback.showError(billingApiError(error, "plansTab.keepError", planChangeErrorMessage));
    } finally {
      setCheckoutTarget(null);
    }
  };

  // Only items the preview marked eligible carry the code; others check out at full price.
  const checkoutWithOptionalPromo = (planCode: string) => {
    const promoCode = checkoutPromoCode(appliedPromo, planCode);
    return promoCode
      ? createSubscriptionCheckout(planCode, { promoCode })
      : createSubscriptionCheckout(planCode);
  };

  const handlePlanCheckout = async (plan: PlanItem, selectedProvider: PaymentProvider = provider) => {
    setCheckoutTarget(plan.code);
    feedback.clear();
    try {
      const session =
        selectedProvider === "VIETQR"
          ? await createSubscriptionCheckout(plan.code, { provider: "VIETQR" })
          : await checkoutWithOptionalPromo(plan.code);
      if (selectedProvider === "VIETQR" || session.provider === "VIETQR") {
        setVietqrPlan(plan);
        setVietqrSession(session);
        return;
      }
      feedback.showStatus(
        billingText("plansTab.checkoutSuccess", {
          planName: plan.name,
          price: parseDecimalNumber(session.amountUsd ?? plan.priceUsd),
        })
      );
      if (session.checkoutUrl) {
        redirectToStripeCheckout(session.checkoutUrl);
      }
    } catch (error) {
      feedback.showError(billingApiError(error, "plansTab.checkoutError", planChangeErrorMessage));
    } finally {
      setCheckoutTarget(null);
    }
  };

  const periodEndFormatted = formatDate(subscription?.currentPeriodEnd, locale);
  const currentPlanCode = subscription?.planCode ?? null;
  const currentPlanSortOrder = plans.find((p) => p.code === currentPlanCode)?.sortOrder ?? 0;
  const scheduledDowngradeCode =
    subscription && !subscription.cancelAtPeriodEnd ? subscription.scheduledPlanCode : null;
  const scheduledDowngradeName =
    plans.find((p) => p.code === scheduledDowngradeCode)?.name ?? scheduledDowngradeCode;
  const route = downgradeRoute(subscription);

  return (
    <div className="space-y-6">
      {subscription && (
        <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">
                  {t("plansTab.currentPlanLabel")}
                </span>
                <span
                  data-testid="current-plan-code"
                  className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-xs font-bold text-indigo-700"
                >
                  {subscription.planName} ({subscription.planCode})
                </span>
                <span
                  data-testid="subscription-status-badge"
                  className={cn(
                    "rounded-full px-2 py-0.5 text-[11px] font-semibold",
                    getStatusBadgeClass(subscription.status)
                  )}
                >
                  {subscription.status}
                </span>
              </div>
              <p className="text-xs text-muted-foreground">
                {periodEndFormatted
                  ? t("plansTab.periodEndInfo", {
                      date: periodEndFormatted,
                      provider: subscription.paymentProvider,
                    })
                  : t("plansTab.freePlanInfo")}
              </p>
              {subscription.cancelAtPeriodEnd && (
                <p
                  data-testid="cancel-scheduled-banner"
                  className="text-xs font-semibold text-amber-700"
                >
                  {t("plansTab.cancelScheduledPrefix")}{" "}
                  {subscription.scheduledPlanCode ?? PLAN_CODE.FREE}{" "}
                  {periodEndFormatted
                    ? t("plansTab.afterDate", { date: periodEndFormatted })
                    : t("plansTab.endOfPeriod")}
                  .
                </p>
              )}
              {scheduledDowngradeCode && (
                <p
                  data-testid="downgrade-scheduled-banner"
                  className="text-xs font-semibold text-amber-700"
                >
                  {t("plansTab.downgradeScheduledPrefix")} {scheduledDowngradeName}{" "}
                  {periodEndFormatted
                    ? t("plansTab.fromAfterDate", { date: periodEndFormatted })
                    : t("plansTab.nextRenewal")}
                  .{" "}
                  <button
                    type="button"
                    disabled={checkoutTarget !== null}
                    onClick={() => void handleKeepCurrentPlan()}
                    className="font-semibold text-indigo-700 underline underline-offset-2 hover:text-indigo-800 disabled:opacity-60"
                  >
                    {t("plansTab.keepCurrentBtn")}
                  </button>
                </p>
              )}
            </div>

            <div className="flex flex-wrap items-center gap-2">
              {subscription.paymentProvider === "VIETQR" &&
                subscription.planCode !== PLAN_CODE.FREE &&
                (subscription.status === SUBSCRIPTION_STATUS.ACTIVE ||
                  subscription.status === SUBSCRIPTION_STATUS.PAST_DUE) && (() => {
                  const currentPlan = plans.find((p) => p.code === subscription.planCode);
                  if (!currentPlan) return null;
                  return (
                    <button
                      type="button"
                      disabled={checkoutTarget !== null}
                      onClick={() => void handlePlanCheckout(currentPlan, "VIETQR")}
                      className="inline-flex h-10 items-center justify-center rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white transition-colors hover:bg-indigo-700 disabled:opacity-60"
                    >
                      {t("plansTab.renewVietqrBtn")}
                    </button>
                  );
                })()}

              {canCancel(subscription) && (
                <button
                  ref={cancelTriggerRef}
                  type="button"
                  onClick={() => setIsCancelModalOpen(true)}
                  className="inline-flex h-10 items-center justify-center rounded-lg border border-destructive/30 bg-destructive/5 px-4 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/10"
                >
                  {t("plansTab.cancelRenewalBtn")}
                </button>
              )}
            </div>
          </div>
        </section>
      )}

      {plans.length > 0 && (
        <div className="space-y-4">
          <div className="flex justify-end">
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
              itemType="SUBSCRIPTION"
              appliedPromo={appliedPromo}
              onApply={setAppliedPromo}
              onClear={() => setAppliedPromo(null)}
              disabled={checkoutTarget !== null}
            />
          )}
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
            {plans.map((plan) => {
              const relation = getPlanCardRelation(plan, currentPlanCode, currentPlanSortOrder);
              const lockedLabel = lockedDowngradeLabel(
                relation,
                plan.code,
                scheduledDowngradeCode,
                route,
                t
              );
              const opensCheckout =
                lockedLabel === undefined &&
                (relation === "upgrade" || (relation === "downgrade" && route === "checkout"));
              return (
                <PlanCard
                  key={plan.code}
                  plan={plan}
                  relation={relation}
                  isBusy={checkoutTarget === plan.code}
                  isCheckoutLocked={checkoutTarget !== null}
                  lockedLabel={lockedLabel}
                  promoItem={
                    opensCheckout ? findPromoPreviewItem(appliedPromo, plan.code) : undefined
                  }
                  onCheckout={(target) =>
                    void (relation === "downgrade" && route === "schedule"
                      ? handlePlanDowngrade(target)
                      : handlePlanCheckout(target))
                  }
                />
              );
            })}
          </div>
        </div>
      )}

      <VietQrPaymentModal
        session={vietqrSession}
        onClose={() => {
          setVietqrSession(null);
          setVietqrPlan(null);
        }}
        onPaid={() => {
          onBillingRefresh?.();
        }}
        onRegenerate={
          vietqrPlan ? () => void handlePlanCheckout(vietqrPlan, "VIETQR") : undefined
        }
        isRegenerating={vietqrPlan !== null && checkoutTarget === vietqrPlan.code}
      />

      {isCancelModalOpen && (
        <CancelSubscriptionModal
          planName={subscription?.planName}
          periodEndFormatted={periodEndFormatted}
          onClose={closeCancelModal}
          onCancelled={handleCancelled}
          onBeforeCancel={feedback.clear}
        />
      )}
    </div>
  );
}
