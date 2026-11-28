"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertTriangle,
  ArrowLeft,
  Check,
  Coins,
  CreditCard,
  Crown,
  Download,
  Gift,
  History,
  Loader2,
  Lock,
  ReceiptText,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from "lucide-react";
import { ApiError } from "@/lib/api-client";
import { StripeCardModal } from "@/components/billing/stripe-card-modal";
import {
  PLAN_CODE,
  SUBSCRIPTION_STATUS,
  type CreditPackListResponse,
  type PlanItem,
  type SubscriptionDetail,
  cancelMySubscription,
  createSubscriptionCheckout,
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
import {
  type PaymentMethodItem,
  type SessionBreakdownResponse,
  type TopupTransactionItem,
  type UsageHistoryItem,
  type WalletDetail,
  confirmPaymentMethod,
  createPaymentMethodSetupIntent,
  createWalletTopupCheckout,
  deletePaymentMethod,
  downloadSessionBreakdownCsv,
  downloadTransactionReceipt,
  getMyWallet,
  getSessionBreakdown,
  listPaymentMethods,
  listTopupHistory,
  listUsageHistory,
  redeemPromoCode,
  updateAutoTopup,
  updateWalletSettings,
} from "@/lib/wallet-api";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";

type BillingTab = "plans" | "packs" | "topup-history" | "usage-history";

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

function formatDateTime(iso?: string | null): string {
  if (!iso) {
    return "—";
  }
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) {
    return "—";
  }
  return date.toLocaleString("vi-VN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function isSafeStripeCheckoutUrl(rawUrl: string): boolean {
  try {
    const parsed = new URL(rawUrl);
    if (parsed.protocol === "https:" && parsed.hostname === "checkout.stripe.com") {
      return true;
    }
    if (typeof window !== "undefined" && parsed.origin === window.location.origin) {
      return true;
    }
    return false;
  } catch {
    return false;
  }
}

function getStatusBadgeClass(status: string): string {
  if (status === SUBSCRIPTION_STATUS.PAST_DUE || status === "PENDING") {
    return "bg-amber-100 text-amber-800";
  }
  if (status === SUBSCRIPTION_STATUS.CANCELLED || status === "FAILED") {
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
  const [walletDetail, setWalletDetail] = useState<WalletDetail | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [statusMessage, setStatusMessage] = useState<string | null>(null);
  const [isCancelModalOpen, setIsCancelModalOpen] = useState(false);
  const [isCancelling, setIsCancelling] = useState(false);
  const [cancelError, setCancelError] = useState<string | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);

  // Stripe Checkout action state
  const [checkoutTarget, setCheckoutTarget] = useState<string | null>(null);

  // Promo redemption state
  const [promoCodeInput, setPromoCodeInput] = useState("");
  const [isRedeemingPromo, setIsRedeemingPromo] = useState(false);

  // Wallet settings & Auto Top-up / Saved Cards state
  const [isSavingSettings, setIsSavingSettings] = useState(false);
  const [paymentMethods, setPaymentMethods] = useState<PaymentMethodItem[]>([]);
  const [isLoadingCards, setIsLoadingCards] = useState(false);
  const [isCardActionBusy, setIsCardActionBusy] = useState(false);
  const [activeSetupClientSecret, setActiveSetupClientSecret] = useState<string | null>(null);
  const [autoTopupThreshold, setAutoTopupThreshold] = useState("500");
  const [autoTopupPack, setAutoTopupPack] = useState("PACK_S");
  const [isSavingAutoTopup, setIsSavingAutoTopup] = useState(false);

  // History tabs state
  const [topupItems, setTopupItems] = useState<TopupTransactionItem[]>([]);
  const [topupFilterType, setTopupFilterType] = useState<string>("");
  const [isLoadingTopupHistory, setIsLoadingTopupHistory] = useState(false);
  const [downloadingReceiptId, setDownloadingReceiptId] = useState<string | null>(null);

  const [usageItems, setUsageItems] = useState<UsageHistoryItem[]>([]);
  const [usageFilterEvent, setUsageFilterEvent] = useState<string>("");
  const [isLoadingUsageHistory, setIsLoadingUsageHistory] = useState(false);

  // Session breakdown modal state
  const [breakdownData, setBreakdownData] = useState<SessionBreakdownResponse | null>(null);
  const [isLoadingBreakdown, setIsLoadingBreakdown] = useState(false);
  const [isDownloadingBreakdownCsv, setIsDownloadingBreakdownCsv] = useState(false);
  const [breakdownError, setBreakdownError] = useState<string | null>(null);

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

  // Read Stripe redirect query param (?checkout=success|cancel) once on mount.
  useEffect(() => {
    if (typeof window === "undefined") {
      return;
    }
    const params = new URLSearchParams(window.location.search);
    const checkoutState = params.get("checkout");
    if (checkoutState === "success") {
      setStatusMessage(
        "Thanh toán Stripe đã được ghi nhận. Số dư ví và quyền lợi gói của bạn đang được đồng bộ."
      );
    } else if (checkoutState === "cancel") {
      setStatusMessage("Bạn đã hủy phiên thanh toán Stripe. Không có khoản phí nào bị trừ.");
    }
  }, []);

  useEffect(() => {
    let cancelled = false;

    const loadBillingData = async () => {
      setIsLoading(true);
      setErrorMessage(null);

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

      if (walletRes.status === "fulfilled") {
        setWalletDetail(walletRes.value);
        if (walletRes.value.autoTopupThresholdCredits) {
          setAutoTopupThreshold(
            String(parseDecimalNumber(walletRes.value.autoTopupThresholdCredits, 500))
          );
        }
        if (walletRes.value.autoTopupPackCode) {
          setAutoTopupPack(walletRes.value.autoTopupPackCode);
        }
      } else {
        setWalletDetail(null);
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

  // Load saved payment cards when BUSINESS+ host opens the Packs & Wallet tab.
  useEffect(() => {
    if (activeTab !== "packs" || !subscription?.entitlements.allowAutoTopup) {
      return;
    }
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
  }, [activeTab, subscription?.entitlements.allowAutoTopup]);

  // Load Top-up history on tab visit or filter change.
  useEffect(() => {
    if (activeTab !== "topup-history") {
      return;
    }
    let cancelled = false;
    const fetchHistory = async () => {
      setIsLoadingTopupHistory(true);
      try {
        const res = await listTopupHistory({
          type: topupFilterType || undefined,
          page: 1,
          limit: 25,
        });
        if (!cancelled) {
          setTopupItems(res.items);
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMessage(
            err instanceof ApiError ? err.message : "Không thể tải lịch sử nạp tiền."
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingTopupHistory(false);
        }
      }
    };
    void fetchHistory();
    return () => {
      cancelled = true;
    };
  }, [activeTab, topupFilterType, reloadNonce]);

  // Load Usage history on tab visit or filter change.
  useEffect(() => {
    if (activeTab !== "usage-history") {
      return;
    }
    let cancelled = false;
    const fetchUsage = async () => {
      setIsLoadingUsageHistory(true);
      try {
        const res = await listUsageHistory({
          eventType: usageFilterEvent || undefined,
          page: 1,
          limit: 25,
        });
        if (!cancelled) {
          setUsageItems(res.items);
        }
      } catch (err) {
        if (!cancelled) {
          setErrorMessage(
            err instanceof ApiError ? err.message : "Không thể tải lịch sử sử dụng Credit."
          );
        }
      } finally {
        if (!cancelled) {
          setIsLoadingUsageHistory(false);
        }
      }
    };
    void fetchUsage();
    return () => {
      cancelled = true;
    };
  }, [activeTab, usageFilterEvent, reloadNonce]);

  useEffect(() => {
    if (!breakdownData) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setBreakdownData(null);
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [breakdownData]);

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

  const handlePlanCheckout = async (plan: PlanItem) => {
    setCheckoutTarget(plan.code);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const session = await createSubscriptionCheckout(plan.code);
      setStatusMessage(
        `Đã khởi tạo phiên thanh toán Stripe cho gói ${plan.name} ($${parseDecimalNumber(plan.priceUsd)}/tháng).`
      );
      if (typeof window !== "undefined" && isSafeStripeCheckoutUrl(session.checkoutUrl)) {
        window.location.assign(session.checkoutUrl);
      }
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError
          ? error.message
          : "Không thể khởi tạo phiên thanh toán Stripe. Vui lòng thử lại."
      );
    } finally {
      setCheckoutTarget(null);
    }
  };

  const handlePackCheckout = async (packCode: string, packName: string) => {
    setCheckoutTarget(packCode);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const session = await createWalletTopupCheckout(packCode);
      setStatusMessage(
        `Đã khởi tạo phiên thanh toán Stripe cho ${packName} (+${formatCredits(parseDecimalNumber(session.creditsGranted))}).`
      );
      if (typeof window !== "undefined" && isSafeStripeCheckoutUrl(session.checkoutUrl)) {
        window.location.assign(session.checkoutUrl);
      }
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError
          ? error.message
          : "Không thể tạo lệnh nạp Credit qua Stripe. Vui lòng thử lại."
      );
    } finally {
      setCheckoutTarget(null);
    }
  };

  const handleRedeemPromo = async (e: React.FormEvent) => {
    e.preventDefault();
    const trimmed = promoCodeInput.trim();
    if (!trimmed) {
      return;
    }
    setIsRedeemingPromo(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const result = await redeemPromoCode(trimmed);
      setWalletDetail(result.wallet);
      setPromoCodeInput("");
      setStatusMessage(
        `Áp dụng mã ${result.code} thành công! Đã cộng ${formatCredits(parseDecimalNumber(result.creditsGranted))} vào ngăn Khuyến mãi.`
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError
          ? error.message
          : "Mã khuyến mãi không hợp lệ hoặc đã được sử dụng."
      );
    } finally {
      setIsRedeemingPromo(false);
    }
  };

  const handleToggleAutoDegrade = async () => {
    if (!walletDetail) {
      return;
    }
    setIsSavingSettings(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await updateWalletSettings(!walletDetail.autoDegradeTts);
      setWalletDetail(updated);
      setStatusMessage(
        updated.autoDegradeTts
          ? "Đã bật tự động hạ cấp TTS sang Text-only khi ví còn dưới 1 phút."
          : "Đã tắt tự động hạ cấp TTS."
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError
          ? error.message
          : "Không thể cập nhật cài đặt bảo vệ ví lúc này."
      );
    } finally {
      setIsSavingSettings(false);
    }
  };

  const finalizePaymentMethod = async (paymentMethodId: string) => {
    const saved = await confirmPaymentMethod(paymentMethodId);
    setPaymentMethods((prev) => [
      saved,
      ...prev
        .filter((item) => item.id !== saved.id)
        .map((item) => ({ ...item, isDefault: false })),
    ]);
    const refreshedWallet = await getMyWallet();
    setWalletDetail(refreshedWallet);
    setActiveSetupClientSecret(null);
    setStatusMessage(
      `Đã lưu thẻ ${saved.brand.toUpperCase()} •••• ${saved.last4} làm phương thức mặc định.`
    );
  };

  const handleAddStripeCard = async () => {
    setIsCardActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const intent = await createPaymentMethodSetupIntent();
      // Auto-confirm synthetic pm_mock_* handles only when running against offline MockStripeClient.
      if (!intent.setupIntentId.startsWith("seti_mock_")) {
        setActiveSetupClientSecret(intent.clientSecret);
        return;
      }
      const mockPmId = `pm_mock_${intent.setupIntentId.slice(-8)}`;
      await finalizePaymentMethod(mockPmId);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể liên kết thẻ Stripe lúc này."
      );
    } finally {
      setIsCardActionBusy(false);
    }
  };

  const handleDeleteCard = async (pmId: string) => {
    setIsCardActionBusy(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      await deletePaymentMethod(pmId);
      setPaymentMethods((prev) => prev.filter((item) => item.id !== pmId));
      const refreshedWallet = await getMyWallet();
      setWalletDetail(refreshedWallet);
      setStatusMessage("Đã xóa thẻ thanh toán. Nếu là thẻ mặc định, Auto Top-up đã được tắt.");
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể xóa thẻ thanh toán."
      );
    } finally {
      setIsCardActionBusy(false);
    }
  };

  const handleSaveAutoTopup = async (nextEnabled: boolean) => {
    const parsedThreshold = Number(autoTopupThreshold);
    if (nextEnabled && (!Number.isFinite(parsedThreshold) || parsedThreshold < 100)) {
      setErrorMessage("Ngưỡng kích hoạt Auto Top-up phải từ 100 Cr trở lên.");
      return;
    }
    setIsSavingAutoTopup(true);
    setErrorMessage(null);
    setStatusMessage(null);
    try {
      const updated = await updateAutoTopup({
        enabled: nextEnabled,
        thresholdCredits: Number.isFinite(parsedThreshold)
          ? parsedThreshold.toFixed(2)
          : "500.00",
        packCode: autoTopupPack,
      });
      setWalletDetail(updated);
      setStatusMessage(
        updated.autoTopupEnabled
          ? `Đã bật Auto Top-up (${updated.autoTopupPackCode}) khi ví dưới ${formatCredits(parseDecimalNumber(updated.autoTopupThresholdCredits))}.`
          : "Đã tắt Auto Top-up."
      );
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể cập nhật cấu hình Auto Top-up."
      );
    } finally {
      setIsSavingAutoTopup(false);
    }
  };

  const handleDownloadReceipt = async (tx: TopupTransactionItem, vat = false) => {
    setDownloadingReceiptId(tx.id);
    setErrorMessage(null);
    try {
      const blob = await downloadTransactionReceipt(tx.id, { vat });
      const blobUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = blobUrl;
      anchor.download = `receipt-${tx.transactionId}.pdf`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(blobUrl);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể tải biên lai PDF."
      );
    } finally {
      setDownloadingReceiptId(null);
    }
  };

  const handleOpenBreakdown = async (roomId: string) => {
    setIsLoadingBreakdown(true);
    setBreakdownError(null);
    setErrorMessage(null);
    try {
      const data = await getSessionBreakdown(roomId);
      setBreakdownData(data);
    } catch (error) {
      setErrorMessage(
        error instanceof ApiError ? error.message : "Không thể tải bảng kê đối soát phiên dịch."
      );
    } finally {
      setIsLoadingBreakdown(false);
    }
  };

  const handleDownloadBreakdownCsv = async (roomId: string) => {
    setIsDownloadingBreakdownCsv(true);
    setBreakdownError(null);
    try {
      const blob = await downloadSessionBreakdownCsv(roomId);
      const blobUrl = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = blobUrl;
      anchor.download = `session-breakdown-${roomId}.csv`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(blobUrl);
    } catch (error) {
      setBreakdownError(
        error instanceof ApiError ? error.message : "Không thể tải file CSV đối soát phiên."
      );
    } finally {
      setIsDownloadingBreakdownCsv(false);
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

  const wallet = walletDetail ?? me?.wallet ?? null;
  const totalCredits = parseDecimalNumber(
    wallet && "totalCredits" in wallet ? wallet.totalCredits : wallet?.balance,
    0
  );
  const promoCredits = parseDecimalNumber(wallet?.promoCredits, 0);
  const planCredits = parseDecimalNumber(wallet?.planCredits, 0);
  const topupCredits = parseDecimalNumber(wallet?.topupCredits, 0);
  const promoExpiryFormatted = formatDate(wallet?.promoExpiresAt);
  const planExpiryFormatted = formatDate(wallet?.planCreditsExpiresAt);
  const periodEndFormatted = formatDate(subscription?.currentPeriodEnd);
  const pastDueSinceFormatted = formatDate(subscription?.pastDueSince);

  const allowAutoDegradeTts = Boolean(subscription?.entitlements.allowAutoDegradeTts);
  const allowAutoTopup = Boolean(subscription?.entitlements.allowAutoTopup);
  const allowVatInvoice = Boolean(subscription?.entitlements.allowVatInvoice);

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
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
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
            Quản lý gói Subscription, nạp thêm Credit qua Stripe, mã khuyến mãi và lịch sử đối soát.
          </p>
        </div>

        <div
          role="tablist"
          aria-label="Mục thanh toán và ví Credit"
          className="inline-flex flex-wrap rounded-xl border border-border bg-card p-1 shadow-sm"
        >
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "plans"}
            onClick={() => setActiveTab("plans")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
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
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
              activeTab === "packs"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <Coins className="h-3.5 w-3.5" />
            <span>Mua thêm Credit</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "topup-history"}
            onClick={() => setActiveTab("topup-history")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
              activeTab === "topup-history"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <ReceiptText className="h-3.5 w-3.5" />
            <span>Lịch sử nạp tiền</span>
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeTab === "usage-history"}
            onClick={() => setActiveTab("usage-history")}
            className={cn(
              "inline-flex items-center gap-1.5 rounded-lg px-3.5 py-2 text-xs font-semibold transition-all",
              activeTab === "usage-history"
                ? "bg-indigo-600 text-white shadow-sm"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            <History className="h-3.5 w-3.5" />
            <span>Lịch sử sử dụng</span>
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
            <p className="font-bold">
              Gia hạn thẻ thất bại — Đang trong 3 ngày ân hạn (Grace Period)
            </p>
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

      {/* TAB 1: PLANS */}
      {activeTab === "plans" && (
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
                const isBusy = checkoutTarget === plan.code;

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
                      disabled={isCurrent || plan.code === PLAN_CODE.FREE || checkoutTarget !== null}
                      onClick={() => void handlePlanCheckout(plan)}
                      className={cn(
                        "mt-5 inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg text-xs font-semibold transition-all disabled:opacity-70",
                        isCurrent
                          ? "cursor-default bg-indigo-50 text-indigo-700"
                          : plan.code === PLAN_CODE.FREE
                            ? "cursor-not-allowed border border-border bg-muted text-muted-foreground"
                            : isDowngrade
                              ? "border border-indigo-200 bg-background text-indigo-700 hover:bg-indigo-50"
                              : "bg-indigo-600 text-white hover:bg-indigo-700"
                      )}
                    >
                      {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      <span>{ctaLabel}</span>
                    </button>
                  </section>
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* TAB 2: PACKS, PROMO & WALLET SETTINGS */}
      {activeTab === "packs" && (
        <div className="space-y-6">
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

          {/* 3 Fixed Credit Packs (Stripe Checkout) */}
          {creditPacks && (
            <section className="space-y-4">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-indigo-600" />
                <h2 className="text-base font-bold text-foreground">
                  Gói nạp lẻ cố định qua Stripe (Ưu đãi gói {creditPacks.planCode}: +
                  {creditPacks.topupBonusPct}% Bonus)
                </h2>
              </div>

              <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
                {creditPacks.packs.map((pack) => {
                  const bonusNum = parseDecimalNumber(pack.bonusCredits);
                  const totalNum = parseDecimalNumber(pack.totalCredits);
                  const baseNum = parseDecimalNumber(pack.baseCredits);
                  const priceNum = parseDecimalNumber(pack.priceUsd);
                  const isBusy = checkoutTarget === pack.code;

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
                        disabled={checkoutTarget !== null}
                        onClick={() => void handlePackCheckout(pack.code, pack.name)}
                        className="mt-5 inline-flex h-10 w-full items-center justify-center gap-1.5 rounded-lg bg-indigo-600 text-xs font-semibold text-white transition-colors hover:bg-indigo-700 disabled:opacity-60"
                      >
                        {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                        <span>Mua {pack.name}</span>
                      </button>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {/* Promo Code Redemption + Cost Protection Settings */}
          <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
            <section className="rounded-2xl border border-border bg-card p-5 shadow-sm">
              <div className="flex items-center gap-2">
                <Gift className="h-4 w-4 text-amber-600" />
                <h2 className="text-sm font-bold text-foreground">Nhập mã khuyến mãi (Promo Code)</h2>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Credit từ mã khuyến mãi được cộng vào ngăn Khuyến mãi và ưu tiên trừ trước.
              </p>
              <form onSubmit={(e) => void handleRedeemPromo(e)} className="mt-4 flex gap-2">
                <input
                  type="text"
                  value={promoCodeInput}
                  onChange={(e) => setPromoCodeInput(e.target.value.toUpperCase())}
                  placeholder="VD: LAUNCH500"
                  aria-label="Mã khuyến mãi"
                  className="h-10 flex-1 rounded-lg border border-border bg-background px-3 text-xs font-semibold uppercase tracking-wider text-foreground focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={isRedeemingPromo || !promoCodeInput.trim()}
                  className="inline-flex h-10 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                >
                  {isRedeemingPromo && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                  <span>Áp dụng</span>
                </button>
              </form>
            </section>

            <section className="rounded-2xl border border-border bg-card p-5 shadow-sm">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="h-4 w-4 text-emerald-600" />
                  <h2 className="text-sm font-bold text-foreground">
                    Bảo vệ chi phí (Auto Degrade TTS)
                  </h2>
                </div>
                {!allowAutoDegradeTts && (
                  <span className="inline-flex items-center gap-1 rounded bg-amber-50 px-2 py-0.5 text-[10px] font-semibold text-amber-700">
                    <Lock className="h-3 w-3" />
                    PRO+
                  </span>
                )}
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                Tự động hạ từ giọng nói TTS xuống chỉ phụ đề văn bản khi số dư ví còn dưới 1 phút để
                kéo dài thời lượng cuộc họp.
              </p>
              <div className="mt-4 flex items-center justify-between">
                <span className="text-xs font-semibold text-foreground">
                  Trạng thái: {walletDetail?.autoDegradeTts ? "Đang bật" : "Đang tắt"}
                </span>
                <button
                  type="button"
                  role="switch"
                  aria-label="Tự động hạ cấp TTS"
                  aria-checked={Boolean(walletDetail?.autoDegradeTts)}
                  disabled={!allowAutoDegradeTts || isSavingSettings || !walletDetail}
                  onClick={() => void handleToggleAutoDegrade()}
                  className={cn(
                    "relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors disabled:cursor-not-allowed disabled:opacity-50",
                    walletDetail?.autoDegradeTts ? "bg-indigo-600" : "bg-slate-200"
                  )}
                >
                  <span
                    className={cn(
                      "pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition",
                      walletDetail?.autoDegradeTts ? "translate-x-5" : "translate-x-0"
                    )}
                  />
                </button>
              </div>
            </section>
          </div>

          {/* Saved Cards & Auto Top-up (BUSINESS+) */}
          <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <CreditCard className="h-4 w-4 text-indigo-600" />
                <h2 className="text-base font-bold text-foreground">
                  Thẻ thanh toán đã lưu &amp; Tự động nạp Credit (Auto Top-up)
                </h2>
              </div>
              {!allowAutoTopup && (
                <span className="inline-flex items-center gap-1 rounded-full bg-amber-50 px-2.5 py-0.5 text-[11px] font-semibold text-amber-700">
                  <Lock className="h-3 w-3" />
                  Mở khóa từ gói BUSINESS+
                </span>
              )}
            </div>

            {!allowAutoTopup ? (
              <p className="mt-2 text-xs text-muted-foreground">
                Nâng cấp lên gói Business hoặc Enterprise để lưu thẻ Stripe (PCI-DSS) và tự động nạp
                Credit không gián đoạn khi sự kiện đang diễn ra.
              </p>
            ) : (
              <div className="mt-4 grid grid-cols-1 gap-6 lg:grid-cols-2">
                {/* Saved Cards List */}
                <div className="space-y-3">
                  <div className="flex items-center justify-between">
                    <h3 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
                      Thẻ Stripe đã lưu
                    </h3>
                    <button
                      type="button"
                      disabled={isCardActionBusy}
                      onClick={() => void handleAddStripeCard()}
                      className="inline-flex items-center gap-1 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-semibold text-indigo-700 hover:bg-indigo-100 disabled:opacity-60"
                    >
                      {isCardActionBusy && <Loader2 className="h-3 w-3 animate-spin" />}
                      <span>+ Liên kết thẻ Stripe</span>
                    </button>
                  </div>

                  {isLoadingCards ? (
                    <p className="text-xs text-muted-foreground">Đang tải danh sách thẻ...</p>
                  ) : paymentMethods.length === 0 ? (
                    <p className="rounded-xl border border-dashed border-border p-4 text-xs text-muted-foreground">
                      Chưa có thẻ nào được lưu. Liên kết thẻ để kích hoạt Auto Top-up.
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
                                  Mặc định
                                </span>
                              )}
                            </p>
                            <p className="text-[11px] text-muted-foreground">
                              Hết hạn {String(pm.expMonth).padStart(2, "0")}/{pm.expYear}
                            </p>
                          </div>
                          <button
                            type="button"
                            aria-label={`Xóa thẻ ${pm.last4}`}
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
                    Cấu hình Auto Top-up
                  </h3>
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <label className="space-y-1 text-xs">
                      <span className="font-semibold text-foreground">Ngưỡng kích hoạt (Cr)</span>
                      <input
                        type="number"
                        min={100}
                        step={50}
                        value={autoTopupThreshold}
                        onChange={(e) => setAutoTopupThreshold(e.target.value)}
                        className="h-9 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground"
                      />
                    </label>
                    <label className="space-y-1 text-xs">
                      <span className="font-semibold text-foreground">Gói tự động nạp</span>
                      <select
                        value={autoTopupPack}
                        onChange={(e) => setAutoTopupPack(e.target.value)}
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
                      Trạng thái:{" "}
                      <strong className="text-foreground">
                        {walletDetail?.autoTopupEnabled ? "Đang bật" : "Đang tắt"}
                      </strong>
                    </span>
                    <button
                      type="button"
                      disabled={isSavingAutoTopup}
                      onClick={() => void handleSaveAutoTopup(!walletDetail?.autoTopupEnabled)}
                      className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
                    >
                      {isSavingAutoTopup && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                      <span>
                        {walletDetail?.autoTopupEnabled ? "Tắt Auto Top-up" : "Bật Auto Top-up"}
                      </span>
                    </button>
                  </div>
                </div>
              </div>
            )}
          </section>
        </div>
      )}

      {/* TAB 3: TOP-UP & PAYMENT HISTORY */}
      {activeTab === "topup-history" && (
        <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-bold text-foreground">Lịch sử Nạp tiền &amp; Mua gói</h2>
              <p className="text-xs text-muted-foreground">
                Theo dõi các giao dịch Subscription, Top-up Pack, Auto Top-up, Promo và tải biên lai
                PDF.
              </p>
            </div>
            <select
              aria-label="Lọc loại giao dịch"
              value={topupFilterType}
              onChange={(e) => setTopupFilterType(e.target.value)}
              className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
            >
              <option value="">Tất cả loại giao dịch</option>
              <option value="SUBSCRIPTION">Subscription</option>
              <option value="TOP_UP">Top-up Pack</option>
              <option value="AUTO_TOP_UP">Auto Top-up</option>
              <option value="PROMO_CREDIT">Promo Credit</option>
            </select>
          </div>

          {isLoadingTopupHistory ? (
            <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              Đang tải lịch sử nạp tiền...
            </div>
          ) : topupItems.length === 0 ? (
            <p className="py-10 text-center text-xs text-muted-foreground">
              Chưa có giao dịch nạp tiền nào.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-[11px] uppercase text-muted-foreground">
                  <tr>
                    <th className="py-2.5 pr-4">Thời gian</th>
                    <th className="py-2.5 pr-4">Loại / Gói</th>
                    <th className="py-2.5 pr-4">Cổng</th>
                    <th className="py-2.5 pr-4 text-right">Số tiền</th>
                    <th className="py-2.5 pr-4 text-right">Credits (+Bonus)</th>
                    <th className="py-2.5 pr-4">Trạng thái</th>
                    <th className="py-2.5 text-right">Biên lai</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {topupItems.map((tx) => (
                    <tr key={tx.id}>
                      <td className="py-3 pr-4 text-muted-foreground">
                        {formatDateTime(tx.createdAt)}
                      </td>
                      <td className="py-3 pr-4 font-semibold text-foreground">
                        {tx.type}
                        {(tx.planCode || tx.packCode) && (
                          <span className="ml-1.5 rounded bg-muted px-1.5 py-0.5 text-[10px] font-medium text-muted-foreground">
                            {tx.planCode ?? tx.packCode}
                          </span>
                        )}
                      </td>
                      <td className="py-3 pr-4 text-muted-foreground">{tx.provider}</td>
                      <td className="py-3 pr-4 text-right tabular-nums font-medium">
                        ${parseDecimalNumber(tx.amountUsd).toFixed(2)}
                      </td>
                      <td className="py-3 pr-4 text-right tabular-nums font-semibold text-emerald-700">
                        +{formatCredits(parseDecimalNumber(tx.creditsGranted))}
                        {parseDecimalNumber(tx.bonusCredits) > 0 && (
                          <span className="block text-[10px] text-muted-foreground">
                            (gồm +{formatCredits(parseDecimalNumber(tx.bonusCredits))} bonus)
                          </span>
                        )}
                      </td>
                      <td className="py-3 pr-4">
                        <span
                          className={cn(
                            "rounded-full px-2 py-0.5 text-[10px] font-semibold",
                            getStatusBadgeClass(tx.status)
                          )}
                        >
                          {tx.status}
                        </span>
                      </td>
                      <td className="py-3 text-right">
                        {tx.receiptUrl ? (
                          <button
                            type="button"
                            disabled={downloadingReceiptId === tx.id}
                            onClick={() => void handleDownloadReceipt(tx, allowVatInvoice)}
                            className="inline-flex items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-muted disabled:opacity-60"
                          >
                            <Download className="h-3 w-3" />
                            <span>{allowVatInvoice ? "VAT PDF" : "PDF"}</span>
                          </button>
                        ) : (
                          <span className="text-muted-foreground">—</span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* TAB 4: USAGE LEDGER HISTORY */}
      {activeTab === "usage-history" && (
        <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
          <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
            <div>
              <h2 className="text-base font-bold text-foreground">Lịch sử Sử dụng Credit</h2>
              <p className="text-xs text-muted-foreground">
                Sổ cái bất biến ghi nhận chi tiết từng đợt cấp, khấu trừ phiên dịch và hết hạn
                Credit.
              </p>
            </div>
            <select
              aria-label="Lọc sự kiện sổ cái"
              value={usageFilterEvent}
              onChange={(e) => setUsageFilterEvent(e.target.value)}
              className="h-9 rounded-lg border border-border bg-background px-3 text-xs text-foreground"
            >
              <option value="">Tất cả sự kiện</option>
              <option value="ROOM_USAGE">Phiên dịch (ROOM_USAGE)</option>
              <option value="AI_SUMMARY">AI Summary</option>
              <option value="GRANT_PLAN">Cấp gói tháng</option>
              <option value="GRANT_TOPUP">Nạp thêm Credit</option>
              <option value="GRANT_PROMO">Khuyến mãi</option>
              <option value="CREDIT_EXPIRED">Hết hạn Credit</option>
            </select>
          </div>

          {isLoadingUsageHistory ? (
            <div className="flex items-center justify-center py-12 text-xs text-muted-foreground">
              <Loader2 className="mr-2 h-4 w-4 animate-spin" />
              Đang tải sổ cái Credit...
            </div>
          ) : usageItems.length === 0 ? (
            <p className="py-10 text-center text-xs text-muted-foreground">
              Chưa có biến động Credit nào.
            </p>
          ) : (
            <div className="mt-4 overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-border text-[11px] uppercase text-muted-foreground">
                  <tr>
                    <th className="py-2.5 pr-4">Thời gian</th>
                    <th className="py-2.5 pr-4">Sự kiện</th>
                    <th className="py-2.5 pr-4">Mô tả</th>
                    <th className="py-2.5 pr-4 text-right">Biến động</th>
                    <th className="py-2.5 pr-4 text-right">Số dư sau</th>
                    <th className="py-2.5 text-right">Chi tiết</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border/60">
                  {usageItems.map((entry) => {
                    const delta = parseDecimalNumber(entry.creditsDelta);
                    return (
                      <tr key={entry.id}>
                        <td className="py-3 pr-4 text-muted-foreground">
                          {formatDateTime(entry.createdAt)}
                        </td>
                        <td className="py-3 pr-4">
                          <span className="rounded bg-muted px-2 py-0.5 text-[10px] font-semibold text-foreground">
                            {entry.eventType}
                          </span>
                        </td>
                        <td className="py-3 pr-4 text-foreground">{entry.description}</td>
                        <td
                          className={cn(
                            "py-3 pr-4 text-right tabular-nums font-semibold",
                            delta >= 0 ? "text-emerald-700" : "text-destructive"
                          )}
                        >
                          {delta >= 0 ? "+" : ""}
                          {formatCredits(delta)}
                        </td>
                        <td className="py-3 pr-4 text-right tabular-nums font-medium">
                          {formatCredits(parseDecimalNumber(entry.balanceAfter))}
                        </td>
                        <td className="py-3 text-right">
                          {entry.eventType === "ROOM_USAGE" && entry.referenceId ? (
                            <button
                              type="button"
                              disabled={isLoadingBreakdown}
                              onClick={() => void handleOpenBreakdown(entry.referenceId!)}
                              className="rounded-lg border border-border px-2.5 py-1 text-[11px] font-semibold text-indigo-700 hover:bg-indigo-50"
                            >
                              Đối soát
                            </button>
                          ) : (
                            <span className="text-muted-foreground">—</span>
                          )}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
      )}

      {/* Session Breakdown Modal */}
      {breakdownData && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Bảng kê đối soát phiên dịch"
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              setBreakdownData(null);
            }
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-2xl rounded-2xl border border-border bg-card p-6 shadow-2xl">
            <div className="flex items-center justify-between">
              <div>
                <h3 className="text-base font-bold text-foreground">
                  Đối soát phiên: {breakdownData.roomTitle}
                </h3>
                <p className="text-xs text-muted-foreground">
                  Mã phòng: {breakdownData.roomId} · Tổng trừ:{" "}
                  {formatCredits(parseDecimalNumber(breakdownData.totalCredits))}
                </p>
              </div>
              <button
                type="button"
                aria-label="Đóng bảng kê"
                onClick={() => setBreakdownData(null)}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
              <div className="rounded-lg border border-border p-3 text-xs">
                <p className="text-muted-foreground">STT</p>
                <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(breakdownData.sttCredits))}</p>
              </div>
              <div className="rounded-lg border border-border p-3 text-xs">
                <p className="text-muted-foreground">MT Dịch</p>
                <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(breakdownData.mtCredits))}</p>
              </div>
              <div className="rounded-lg border border-border p-3 text-xs">
                <p className="text-muted-foreground">TTS Giọng nói</p>
                <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(breakdownData.ttsCredits))}</p>
              </div>
              <div className="rounded-lg border border-border p-3 text-xs">
                <p className="text-muted-foreground">Người nghe</p>
                <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(breakdownData.listenerCredits))}</p>
              </div>
            </div>

            {breakdownData.intervals.length > 0 && (
              <div className="mt-4 max-h-56 overflow-y-auto rounded-lg border border-border">
                <table className="w-full text-left text-[11px]">
                  <thead className="sticky top-0 bg-muted text-muted-foreground">
                    <tr>
                      <th className="px-3 py-2">#</th>
                      <th className="px-3 py-2">Thời lượng (s)</th>
                      <th className="px-3 py-2">Người-giây</th>
                      <th className="px-3 py-2">Ký tự MT/TTS</th>
                      <th className="px-3 py-2 text-right">Trừ (Cr)</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/60">
                    {breakdownData.intervals.map((iv) => (
                      <tr key={iv.intervalIndex}>
                        <td className="px-3 py-1.5 font-mono">{iv.intervalIndex}</td>
                        <td className="px-3 py-1.5 tabular-nums">{iv.durationSeconds}</td>
                        <td className="px-3 py-1.5 tabular-nums">{iv.listenerSeconds}</td>
                        <td className="px-3 py-1.5 tabular-nums">
                          {iv.mtCharacterCount} / {iv.ttsCharacterCount}
                        </td>
                        <td className="px-3 py-1.5 text-right font-semibold tabular-nums">
                          {formatCredits(parseDecimalNumber(iv.creditsDeducted))}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {breakdownError && (
              <div
                role="alert"
                className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
              >
                {breakdownError}
              </div>
            )}

            <div className="mt-4 flex justify-end">
              <button
                type="button"
                disabled={isDownloadingBreakdownCsv}
                onClick={() => void handleDownloadBreakdownCsv(breakdownData.roomId)}
                className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3.5 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
              >
                {isDownloadingBreakdownCsv ? (
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                ) : (
                  <Download className="h-3.5 w-3.5" />
                )}
                <span>Xuất CSV</span>
              </button>
            </div>
          </div>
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

      <StripeCardModal
        isOpen={Boolean(activeSetupClientSecret)}
        clientSecret={activeSetupClientSecret}
        onClose={() => setActiveSetupClientSecret(null)}
        onConfirmed={finalizePaymentMethod}
      />
    </div>
  );
}
