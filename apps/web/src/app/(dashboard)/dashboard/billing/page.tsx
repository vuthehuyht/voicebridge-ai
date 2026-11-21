"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Coins,
  Crown,
  Loader2,
  RefreshCw,
  Sparkles,
} from "lucide-react";
import { ApiError } from "@/lib/api-client";
import {
  PLAN_CODE,
  SUBSCRIPTION_STATUS,
  type CreditPackListResponse,
  type PlanItem,
  type SubscriptionDetail,
  cancelMySubscription,
  getMySubscription,
  listCreditPacks,
  listPlans,
} from "@/lib/plan-api";
import {
  sortCreditPacksByOrder,
  sortPlansByOrder,
  summarizePlanFeatures,
} from "@/lib/plan-display";
import { type UserMe, getMe } from "@/lib/user-api";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";

type BillingTab = "plans" | "packs";

function formatDate(iso?: string | null): string | null {
  if (!iso) {
    return null;
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return null;
  }
  return date.toLocaleDateString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
  });
}

function getStatusBadgeClass(status: string): string {
  if (status === SUBSCRIPTION_STATUS.PAST_DUE) {
    return "bg-amber-100 text-amber-800";
  }
  if (status === SUBSCRIPTION_STATUS.CANCELLED) {
    return "bg-destructive/10 text-destructive";
  }
  return "bg-emerald-50 text-emerald-700";
}

export default function BillingPage() {
  const [activeTab, setActiveTab] = useState<BillingTab>("plans");
  const [plans, setPlans] = useState<PlanItem[]>([]);
  const [subscription, setSubscription] = useState<SubscriptionDetail | null>(null);
  const [creditPacks, setCreditPacks] = useState<CreditPackListResponse | null>(null);
  const [me, setMe] = useState<UserMe | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isCancelModalOpen, setIsCancelModalOpen] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  const cancelTriggerRef = useRef<HTMLButtonElement | null>(null);
  const keepPlanButtonRef = useRef<HTMLButtonElement | null>(null);

  const handleRetryLoad = useCallback(() => {
    setReloadNonce((prev) => prev + 1);
  }, []);

  const closeCancelModal = useCallback(() => {
    setIsCancelModalOpen(false);
    setCancelError(null);
    cancelTriggerRef.current?.focus();
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadBillingData = async () => {
      setIsLoading(true);
      setErrorMessage(null);

      const [plansRes, subRes, packsRes, meRes] = await Promise.allSettled([
        listPlans(),
        getMySubscription(),
        listCreditPacks(),
        getMe(),
      ]);

      if (cancelled) {
        return;
      }

      const errors: unknown[] = [];

      if (plansRes.status === "fulfilled") {
        setPlans(sortPlansByOrder(plansRes.value.plans));
      } else {
        setPlans([]);
        errors.push(plansRes.reason);
      }

      if (subRes.status === "fulfilled") {
        setSubscription(subRes.value);
      } else {
        setSubscription(null);
        errors.push(subRes.reason);
      }

      if (packsRes.status === "fulfilled") {
        setCreditPacks({
          ...packsRes.value,
          packs: sortCreditPacksByOrder(packsRes.value.packs),
        });
      } else {
        setCreditPacks(null);
        errors.push(packsRes.reason);
      }

      if (meRes.status === "fulfilled") {
        setMe(meRes.value);
      } else {
        setMe(null);
        errors.push(meRes.reason);
      }

      if (errors.length > 0) {
        const firstApiError = errors.find((err): err is ApiError => err instanceof ApiError);
        setErrorMessage(
          firstApiError
            ? firstApiError.message
            : "Không thể tải đầy đủ thông tin gói dịch vụ và ví Credit. Vui lòng thử lại."
        );
      }

      setIsLoading(false);
    };

    void loadBillingData();
    return () => {
      cancelled = true;
    };
  }, [reloadNonce]);

  useEffect(() => {
    if (!isCancelModalOpen) {
      return;
    }

    keepPlanButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isCancelling) {
        closeCancelModal();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isCancelModalOpen, isCancelling, closeCancelModal]);

  const handleConfirmCancel = async () => {
    setIsCancelling(true);
    setCancelError(null);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await cancelMySubscription();
      setSubscription(updated);
      closeCancelModal();
      setStatusMessage(
        "Đã ghi nhận hủy gia hạn cuối chu kỳ. Quyền lợi gói hiện tại vẫn được giữ nguyên đến hết ngày cuối chu kỳ và toàn bộ Top-up Credits được bảo toàn."
      );
    } catch (error) {
      setCancelError(
        error instanceof ApiError
          ? error.message
          : "Không thể hủy gia hạn lúc này. Vui lòng thử lại."
      );
    } finally {
      setIsCancelling(false);
    }
  };

  if (isLoading) {
    return (
      <div className="flex min-h-[320px] items-center justify-center">
        <div className="inline-flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="h-4 w-4 animate-spin text-primary" />
          <span>Đang tải thông tin gói dịch vụ &amp; ví Credit...</span>
        </div>
      </div>
    );
  }

  const wallet = me?.wallet ?? null;
  const totalCredits = parseDecimalNumber(wallet?.totalCredits ?? wallet?.balance, 0);
  const promoCredits = parseDecimalNumber(wallet?.promoCredits, 0);
  const planCredits = parseDecimalNumber(wallet?.planCredits, 0);
  const topupCredits = parseDecimalNumber(wallet?.topupCredits, 0);
  const promoExpiryFormatted = formatDate(wallet?.promoExpiresAt);
  const planExpiryFormatted = formatDate(wallet?.planCreditsExpiresAt);
  const periodEndFormatted = formatDate(subscription?.currentPeriodEnd);
  const pastDueSinceFormatted = formatDate(subscription?.pastDueSince);

  const currentPlanSortOrder =
    plans.find((p) => p.code === subscription?.planCode)?.sortOrder ?? 0;

  const canCancelSubscription =
    subscription !== null &&
    subscription.planCode !== PLAN_CODE.FREE &&
    !subscription.cancelAtPeriodEnd &&
    (subscription.status === SUBSCRIPTION_STATUS.ACTIVE ||
      subscription.status === SUBSCRIPTION_STATUS.PAST_DUE);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <Link
            href="/dashboard"
            className="inline-flex items-center gap-1.5 text-xs font-semibold text-muted-foreground hover:text-foreground"
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>Quay lại Dashboard</span>
          </Link>
          <h1 className="mt-2 text-2xl font-bold tracking-tight text-foreground">
            Gói dịch vụ &amp; Ví Credit
          </h1>
          <p className="mt-1 text-sm text-muted-foreground">
            Quản lý gói Subscription hiện tại, số dư 3 ngăn Credit và các gói nạp lẻ cố định.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Mục thanh toán và ví Credit"
          className="inline-flex rounded-xl border border-border bg-card p-1 shadow-sm"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "plans"}
            onClick={() => setActiveTab("plans")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold transition-all",
              activeTab === "plans"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Crown className="h-3.5 w-3.5" />
            <span>Gói dịch vụ</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "packs"}
            onClick={() => setActiveTab("packs")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold transition-all",
              activeTab === "packs"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Coins className="h-3.5 w-3.5" />
            <span>Mua thêm Credit</span>
          </button>
        </div>
      </div>

      {errorMessage && (
        <div
          role="alert"
          className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs font-medium text-destructive"
        >
          <span>{errorMessage}</span>
          <button
            type="button"
            onClick={handleRetryLoad}
            className="inline-flex items-center gap-1.5 rounded-lg border border-destructive/30 bg-background px-3 py-1.5 text-xs font-semibold text-destructive hover:bg-destructive/5"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Thử lại</span>
          </button>
        </div>
      )}

      {statusMessage && (
        <div
          role="status"
          className="rounded-xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800"
        >
          {statusMessage}
        </div>
      )}

      {subscription?.status === SUBSCRIPTION_STATUS.PAST_DUE && (
        <div
          role="alert"
          className="flex items-start gap-3 rounded-xl border border-amber-300 bg-amber-50 p-4 text-xs text-amber-900"
        >
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
          <div>
            <p className="font-bold">Gia hạn thẻ thất bại — Đang trong 3 ngày ân hạn (Grace Period)</p>
            <p className="mt-0.5 text-amber-800">
              Quyền lợi gói {subscription.planName} vẫn đang hoạt động. Vui lòng cập nhật phương
              thức thanh toán{" "}
              {pastDueSinceFormatted
                ? `trong vòng 3 ngày kể từ ${pastDueSinceFormatted}`
                : "trong vòng 3 ngày kể từ khi gia hạn thất bại"}{" "}
              để tránh chuyển về gói Free.
            </p>
          </div>
        </div>
      )}

      {activeTab === "plans" ? (
        <div className="space-y-6">
          {/* Current Subscription Card */}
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
                      {periodEndFormatted
                        ? `sau ngày ${periodEndFormatted}`
                        : "vào cuối chu kỳ hiện tại"}
                      .
                    </p>
                  )}
                </div>

                {canCancelSubscription && (
                  <button
                    ref={cancelTriggerRef}
                    type="button"
                    onClick={() => {
                      setCancelError(null);
                      setIsCancelModalOpen(true);
                    }}
                    className="inline-flex h-10 items-center justify-center rounded-lg border border-destructive/30 bg-destructive/5 px-4 text-xs font-semibold text-destructive transition-colors hover:bg-destructive/10"
                  >
                    Hủy gia hạn cuối chu kỳ
                  </button>
                )}
              </div>
            </section>
          )}

          {/* 4 Fixed Plans Grid */}
          {plans.length > 0 && (
            <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
              {plans.map((plan) => {
                const isCurrent = subscription?.planCode === plan.code;
                const priceNum = parseDecimalNumber(plan.priceUsd);
                const monthlyCreditsNum = parseDecimalNumber(plan.monthlyCredits);
                const isDowngrade =
                  subscription !== null &&
                  !isCurrent &&
                  plan.code !== PLAN_CODE.FREE &&
                  currentPlanSortOrder > 0 &&
                  plan.sortOrder < currentPlanSortOrder;

                const ctaLabel = isCurrent
                  ? "Gói hiện tại"
                  : plan.code === PLAN_CODE.FREE
                    ? "Mặc định"
                    : isDowngrade
                      ? `Hạ xuống ${plan.name}`
                      : `Nâng lên ${plan.name}`;

                return (
                  <section
                    key={plan.code}
                    className={cn(
                      "flex flex-col justify-between rounded-2xl border bg-card p-5 shadow-sm",
                      isCurrent
                        ? "border-indigo-600 ring-1 ring-indigo-600/20"
                        : "border-border"
                    )}
                  >
                    <div>
                      <div className="flex items-center justify-between gap-2">
                        <h2 className="text-sm font-bold text-foreground">{plan.name}</h2>
                        {isCurrent && (
                          <span className="rounded-full bg-indigo-600 px-2 py-0.5 text-[10px] font-bold text-white">
                            Đang dùng
                          </span>
                        )}
                      </div>

                      <p className="mt-2 text-2xl font-bold text-foreground">
                        ${priceNum}
                        {priceNum > 0 && (
                          <span className="text-xs font-medium text-muted-foreground">/tháng</span>
                        )}
                      </p>
                      <p className="mt-1 text-xs font-semibold text-indigo-600">
                        {monthlyCreditsNum > 0
                          ? `${formatCredits(monthlyCreditsNum)} / tháng`
                          : "200 Cr dùng thử (1 lần)"}
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        Bonus nạp lẻ: +{plan.topupBonusPct}%
                      </p>

                      <ul className="mt-4 space-y-2 text-xs text-muted-foreground">
                        {summarizePlanFeatures(plan).map((feat) => (
                          <li key={feat} className="flex items-start gap-2">
                            <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                            <span>{feat}</span>
                          </li>
                        ))}
                      </ul>
                    </div>

                    <button
                      type="button"
                      disabled={isCurrent || plan.code === PLAN_CODE.FREE}
                      onClick={() => {
                        setErrorMessage(null);
                        setStatusMessage(
                          isDowngrade
                            ? `Chuyển xuống gói ${plan.name} ($${priceNum}/tháng) qua Stripe & VietQR sẽ mở trong bản EP03-S2/S3.`
                            : `Thanh toán nâng cấp gói ${plan.name} ($${priceNum}/tháng) qua Stripe & VietQR sẽ mở trong bản EP03-S2/S3.`
                        );
                      }}
                      className={cn(
                        "mt-5 h-10 w-full rounded-lg text-xs font-semibold transition-all",
                        isCurrent
                          ? "cursor-default bg-indigo-50 text-indigo-700"
                          : plan.code === PLAN_CODE.FREE
                            ? "cursor-not-allowed border border-border bg-muted text-muted-foreground"
                            : isDowngrade
                              ? "border border-indigo-200 bg-background text-indigo-700 hover:bg-indigo-50"
                              : "bg-indigo-600 text-white hover:bg-indigo-700"
                      )}
                    >
                      {ctaLabel}
                    </button>
                  </section>
                );
              })}
            </div>
          )}
        </div>
      ) : (
        <div className="space-y-6">
          {/* 3-Bucket Wallet Summary */}
          {wallet ? (
            <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
              <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                <div>
                  <h2 className="text-base font-bold text-foreground">
                    Tổng số dư ví Credit 3 ngăn
                  </h2>
                  <p className="text-xs text-muted-foreground">
                    Thứ tự trừ nguyên tử: Khuyến mãi → Gói tháng → Nạp thêm (không hết hạn).
                  </p>
                </div>
                <p className="text-2xl font-bold text-indigo-700 tabular-nums">
                  {formatCredits(totalCredits)}
                </p>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
                <div className="rounded-xl border border-amber-200 bg-amber-50/50 p-4">
                  <p className="text-xs font-semibold text-amber-800">Ngăn 1 · Khuyến mãi</p>
                  <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCredits(promoCredits)}
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">
                    {promoExpiryFormatted
                      ? `Hết hạn: ${promoExpiryFormatted}`
                      : "Chưa có hạn dùng"}
                  </p>
                </div>

                <div className="rounded-xl border border-sky-200 bg-sky-50/50 p-4">
                  <p className="text-xs font-semibold text-sky-800">Ngăn 2 · Gói tháng</p>
                  <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCredits(planCredits)}
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">
                    {planExpiryFormatted
                      ? `Reset vào: ${planExpiryFormatted}`
                      : "Theo chu kỳ gói trả phí"}
                  </p>
                </div>

                <div className="rounded-xl border border-emerald-200 bg-emerald-50/50 p-4">
                  <p className="text-xs font-semibold text-emerald-800">Ngăn 3 · Nạp thêm</p>
                  <p className="mt-1 text-lg font-bold text-foreground tabular-nums">
                    {formatCredits(topupCredits)}
                  </p>
                  <p className="mt-0.5 text-[11px] text-muted-foreground">
                    Bảo toàn 100%, không bao giờ hết hạn
                  </p>
                </div>
              </div>
            </section>
          ) : (
            <section className="rounded-2xl border border-border bg-card p-6 text-xs text-muted-foreground shadow-sm">
              Không thể hiển thị số dư ví Credit 3 ngăn lúc này. Vui lòng bấm Thử lại ở phía trên.
            </section>
          )}

          {/* 3 Fixed Credit Packs */}
          {creditPacks && (
            <section className="space-y-4">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-600" />
                <h2 className="text-base font-bold text-foreground">
                  Gói nạp lẻ cố định (Ưu đãi gói {creditPacks.planCode}: +
                  {creditPacks.topupBonusPct}% Bonus)
                </h2>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {creditPacks.packs.map((pack) => {
                  const bonusNum = parseDecimalNumber(pack.bonusCredits);
                  const totalNum = parseDecimalNumber(pack.totalCredits);
                  const baseNum = parseDecimalNumber(pack.baseCredits);
                  const priceNum = parseDecimalNumber(pack.priceUsd);

                  return (
                    <div
                      key={pack.code}
                      className="flex flex-col justify-between rounded-2xl border border-border bg-card p-5 shadow-sm"
                    >
                      <div>
                        <div className="flex items-center justify-between">
                          <h3 className="text-sm font-bold text-foreground">{pack.name}</h3>
                          <span className="rounded-lg bg-indigo-50 px-2.5 py-1 text-xs font-bold text-indigo-700">
                            ${priceNum}
                          </span>
                        </div>
                        <p className="mt-3 text-2xl font-bold text-foreground tabular-nums">
                          {formatCredits(totalNum)}
                        </p>
                        <p className="mt-1 text-xs text-muted-foreground">
                          Gốc: {formatCredits(baseNum)}
                          {bonusNum > 0 && (
                            <span className="ml-1 font-semibold text-emerald-700">
                              + {formatCredits(bonusNum)} bonus (+{pack.bonusPct}%)
                            </span>
                          )}
                        </p>
                      </div>

                      <button
                        type="button"
                        onClick={() => {
                          setErrorMessage(null);
                          setStatusMessage(
                            `Thanh toán gói ${pack.name} (${formatCredits(totalNum)}) qua Stripe & VietQR sẽ mở trong bản EP03-S2/S3.`
                          );
                        }}
                        className="mt-5 h-10 w-full rounded-lg bg-indigo-600 text-xs font-semibold text-white transition-colors hover:bg-indigo-700"
                      >
                        Mua {pack.name}
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          )}
        </div>
      )}

      {/* Cancel Subscription Confirmation Modal */}
      {isCancelModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Xác nhận hủy gia hạn gói dịch vụ"
          onClick={(e) => {
            if (e.target === e.currentTarget && !isCancelling) {
              closeCancelModal();
            }
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xl">
            <h3 className="text-base font-bold text-foreground">
              Xác nhận hủy gia hạn cuối chu kỳ?
            </h3>
            <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
              Gói <span className="font-semibold text-foreground">{subscription?.planName}</span>{" "}
              vẫn giữ nguyên quyền lợi{" "}
              {periodEndFormatted ? (
                <>
                  đến hết ngày{" "}
                  <span className="font-semibold text-foreground">{periodEndFormatted}</span>
                </>
              ) : (
                "đến hết chu kỳ hiện tại"
              )}
              . Sau đó tài khoản sẽ chuyển về gói Free, Credit gói tháng chưa dùng sẽ reset về 0,
              và 100% Top-up Credits được bảo toàn.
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
                onClick={closeCancelModal}
                className="h-9 rounded-lg border border-border px-4 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
              >
                Giữ lại gói
              </button>
              <button
                type="button"
                disabled={isCancelling}
                onClick={() => void handleConfirmCancel()}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-destructive px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
              >
                {isCancelling && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                <span>Xác nhận hủy gia hạn</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
