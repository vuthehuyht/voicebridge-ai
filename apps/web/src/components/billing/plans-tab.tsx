"use client";

import React, { useCallback, useRef, useState } from "react";
import {
  PLAN_CODE,
  SUBSCRIPTION_STATUS,
  type PlanItem,
  type SubscriptionDetail,
  cancelScheduledDowngrade,
  createSubscriptionCheckout,
  scheduleSubscriptionDowngrade,
} from "@/lib/plan-api";
import { getStatusBadgeClass, planChangeErrorMessage } from "@/lib/plan-display";
import { redirectToStripeCheckout } from "@/lib/stripe-checkout";
import { cn, formatDateVi, parseDecimalNumber } from "@/lib/utils";
import type { BillingFeedback } from "./billing-feedback";
import { CancelSubscriptionModal } from "./cancel-subscription-modal";
import { PlanCard, type PlanCardRelation, getPlanCardRelation } from "./plan-card";

interface PlansTabProps {
  plans: PlanItem[];
  subscription: SubscriptionDetail | null;
  onSubscriptionChange: (subscription: SubscriptionDetail) => void;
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
  route: ReturnType<typeof downgradeRoute>
): string | undefined {
  if (relation !== "downgrade") {
    return undefined;
  }
  if (planCode === scheduledDowngradeCode) {
    return "Đã lên lịch";
  }
  return route === "unavailable" ? "Chưa hỗ trợ hạ gói" : undefined;
}

export function PlansTab({
  plans,
  subscription,
  onSubscriptionChange,
  feedback,
}: PlansTabProps) {
  const [checkoutTarget, setCheckoutTarget] = useState<string | null>(null);
  const [isCancelModalOpen, setIsCancelModalOpen] = useState(false);
  const cancelTriggerRef = useRef<HTMLButtonElement | null>(null);

  const closeCancelModal = useCallback(() => {
    setIsCancelModalOpen(false);
    cancelTriggerRef.current?.focus();
  }, []);

  const handleCancelled = (updated: SubscriptionDetail) => {
    onSubscriptionChange(updated);
    closeCancelModal();
    feedback.showStatus(
      "Đã ghi nhận hủy gia hạn cuối chu kỳ. Quyền lợi gói hiện tại vẫn được giữ nguyên đến hết ngày cuối chu kỳ và toàn bộ Top-up Credits được bảo toàn."
    );
  };

  const handlePlanDowngrade = async (plan: PlanItem) => {
    setCheckoutTarget(plan.code);
    feedback.clear();
    try {
      onSubscriptionChange(await scheduleSubscriptionDowngrade(plan.code));
      feedback.showStatus(
        `Đã lên lịch hạ xuống gói ${plan.name}. Gói hiện tại giữ nguyên quyền lợi đến hết chu kỳ; gói ${plan.name} được áp dụng từ kỳ gia hạn tiếp theo.`
      );
    } catch (error) {
      feedback.showError(planChangeErrorMessage(error, "Không thể lên lịch hạ gói. Vui lòng thử lại."));
    } finally {
      setCheckoutTarget(null);
    }
  };

  const handleKeepCurrentPlan = async () => {
    setCheckoutTarget(KEEP_PLAN_TARGET);
    feedback.clear();
    try {
      onSubscriptionChange(await cancelScheduledDowngrade());
      feedback.showStatus("Đã hủy lịch hạ gói. Gói hiện tại sẽ tiếp tục được gia hạn như cũ.");
    } catch (error) {
      feedback.showError(planChangeErrorMessage(error, "Không thể hủy lịch hạ gói. Vui lòng thử lại."));
    } finally {
      setCheckoutTarget(null);
    }
  };

  const handlePlanCheckout = async (plan: PlanItem) => {
    setCheckoutTarget(plan.code);
    feedback.clear();
    try {
      const session = await createSubscriptionCheckout(plan.code);
      feedback.showStatus(
        `Đã khởi tạo phiên thanh toán Stripe cho gói ${plan.name} ($${parseDecimalNumber(plan.priceUsd)}/tháng).`
      );
      redirectToStripeCheckout(session.checkoutUrl);
    } catch (error) {
      feedback.showError(
        planChangeErrorMessage(error, "Không thể khởi tạo phiên thanh toán Stripe. Vui lòng thử lại.")
      );
    } finally {
      setCheckoutTarget(null);
    }
  };

  const periodEndFormatted = formatDateVi(subscription?.currentPeriodEnd);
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
                  Gói hiện tại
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
                  ? `Hết hạn chu kỳ hiện tại: ${periodEndFormatted} · Cổng thanh toán: ${subscription.paymentProvider}`
                  : "Gói miễn phí không giới hạn thời gian. Nâng cấp bất cứ lúc nào để mở khóa Broadcast & TTS."}
              </p>
              {subscription.cancelAtPeriodEnd && (
                <p
                  data-testid="cancel-scheduled-banner"
                  className="text-xs font-semibold text-amber-700"
                >
                  Đã lên lịch hủy gia hạn — sẽ chuyển về gói{" "}
                  {subscription.scheduledPlanCode ?? PLAN_CODE.FREE}{" "}
                  {periodEndFormatted ? `sau ngày ${periodEndFormatted}` : "vào cuối chu kỳ hiện tại"}
                  .
                </p>
              )}
              {scheduledDowngradeCode && (
                <p
                  data-testid="downgrade-scheduled-banner"
                  className="text-xs font-semibold text-amber-700"
                >
                  Đã lên lịch hạ xuống gói {scheduledDowngradeName}{" "}
                  {periodEndFormatted ? `từ sau ngày ${periodEndFormatted}` : "từ kỳ gia hạn tiếp theo"}
                  .{" "}
                  <button
                    type="button"
                    disabled={checkoutTarget !== null}
                    onClick={() => void handleKeepCurrentPlan()}
                    className="font-semibold text-indigo-700 underline underline-offset-2 hover:text-indigo-800 disabled:opacity-60"
                  >
                    Giữ gói hiện tại
                  </button>
                </p>
              )}
            </div>

            {canCancel(subscription) && (
              <button
                ref={cancelTriggerRef}
                type="button"
                onClick={() => setIsCancelModalOpen(true)}
                className="inline-flex h-10 items-center justify-center rounded-lg border border-destructive/30 bg-destructive/5 px-4 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/10"
              >
                Hủy gia hạn cuối chu kỳ
              </button>
            )}
          </div>
        </section>
      )}

      {plans.length > 0 && (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
          {plans.map((plan) => {
            const relation = getPlanCardRelation(plan, currentPlanCode, currentPlanSortOrder);
            return (
              <PlanCard
                key={plan.code}
                plan={plan}
                relation={relation}
                isBusy={checkoutTarget === plan.code}
                isCheckoutLocked={checkoutTarget !== null}
                lockedLabel={lockedDowngradeLabel(relation, plan.code, scheduledDowngradeCode, route)}
                onCheckout={(target) =>
                  void (relation === "downgrade" && route === "schedule"
                    ? handlePlanDowngrade(target)
                    : handlePlanCheckout(target))
                }
              />
            );
          })}
        </div>
      )}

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
