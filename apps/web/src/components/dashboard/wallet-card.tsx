"use client";

import React, { useEffect, useRef, useState } from "react";
import { AlertTriangle, Crown, Loader2, Lock, Plus, QrCode, X } from "lucide-react";
import { dashboardMessages } from "@/lib/i18n/messages/dashboard";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { CREDIT_PACK_CODE, PLAN_CODE, type CreditPackItem } from "@/lib/plan-api";
import { sortCreditPacksByOrder } from "@/lib/plan-display";
import { cn, formatCredits, formatDate, parseDecimalNumber } from "@/lib/utils";

export interface WalletBuckets {
  promoCredits: number;
  promoExpiresAt?: string | null;
  planCredits: number;
  planCreditsExpiresAt?: string | null;
  topupCredits: number;
}

interface WalletCardProps {
  balance: number;
  buckets?: WalletBuckets;
  planCode?: string;
  planName?: string;
  topupBonusPct?: number;
  creditPacks?: CreditPackItem[];
  allowBroadcast?: boolean;
  allowAutoTopup?: boolean;
  autoTopUp: boolean;
  onToggleAutoTopUp: (nextValue: boolean) => void;
  onTopUpConfirm: (credits: number, method: "stripe" | "vietqr", packCode: string) => void | Promise<void>;
  onViewBilling?: () => void;
}

// Fallback packs used before /api/v1/credit-packs finishes loading.
const FALLBACK_TOP_UP_PACKAGES = [
  { code: CREDIT_PACK_CODE.PACK_S, name: "Starter Pack", baseCredits: 1000, bonusCredits: 0, totalCredits: 1000, priceUsd: 10 },
  { code: CREDIT_PACK_CODE.PACK_M, name: "Growth Pack", baseCredits: 3000, bonusCredits: 0, totalCredits: 3000, priceUsd: 30 },
  { code: CREDIT_PACK_CODE.PACK_L, name: "Scale Pack", baseCredits: 10000, bonusCredits: 0, totalCredits: 10000, priceUsd: 100 },
] as const;

const USD_TO_VND_RATE = 25500;
const BROADCAST_CREDITS_PER_MINUTE = 15;
const ONE_ON_ONE_CREDITS_PER_MINUTE = 7.5;
const LOW_BALANCE_THRESHOLD_CREDITS = 100;
const AUTO_TOP_UP_CREDITS = 1000;

export function WalletCard({
  balance,
  buckets,
  planCode = PLAN_CODE.FREE,
  planName = "Free",
  topupBonusPct = 0,
  creditPacks,
  allowBroadcast,
  allowAutoTopup = false,
  autoTopUp,
  onToggleAutoTopUp,
  onTopUpConfirm,
  onViewBilling,
}: WalletCardProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(dashboardMessages);
  const [isModalOpen, setIsModalOpen] = useState(false);
  const [paymentTab, setPaymentTab] = useState<"stripe" | "vietqr">("stripe");
  const [selectedIndex, setSelectedIndex] = useState<number>(0);
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const triggerButtonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    if (!isModalOpen) {
      return;
    }

    closeButtonRef.current?.focus();
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        setIsModalOpen(false);
        triggerButtonRef.current?.focus();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isModalOpen]);

  const resolvedPacks =
    creditPacks && creditPacks.length > 0
      ? sortCreditPacksByOrder(creditPacks).map((pack) => ({
          code: pack.code,
          name: pack.name,
          baseCredits: parseDecimalNumber(pack.baseCredits),
          bonusCredits: parseDecimalNumber(pack.bonusCredits),
          totalCredits: parseDecimalNumber(pack.totalCredits),
          priceUsd: parseDecimalNumber(pack.priceUsd),
        }))
      : FALLBACK_TOP_UP_PACKAGES;

  const selectedPack = resolvedPacks[selectedIndex] ?? resolvedPacks[0];

  const closeModal = () => {
    setIsModalOpen(false);
    triggerButtonRef.current?.focus();
  };

  const supportsBroadcast = allowBroadcast ?? planCode !== PLAN_CODE.FREE;
  const estimatedRatePerMinute = supportsBroadcast
    ? BROADCAST_CREDITS_PER_MINUTE
    : ONE_ON_ONE_CREDITS_PER_MINUTE;
  const estimatedMinutes = Math.max(0, Math.floor(balance / estimatedRatePerMinute));
  const isLowBalance = balance < LOW_BALANCE_THRESHOLD_CREDITS;

  const promoCredits = buckets?.promoCredits ?? 0;
  const planCredits = buckets?.planCredits ?? 0;
  const topupCredits = buckets?.topupCredits ?? balance;
  const bucketTotal = promoCredits + planCredits + topupCredits;
  const promoPct = bucketTotal > 0 ? (promoCredits / bucketTotal) * 100 : 0;
  const planPct = bucketTotal > 0 ? (planCredits / bucketTotal) * 100 : 0;
  const topupPct = bucketTotal > 0 ? (topupCredits / bucketTotal) * 100 : 0;
  const promoExpiryLabel = formatDate(buckets?.promoExpiresAt, locale);
  const planExpiryLabel = formatDate(buckets?.planCreditsExpiresAt, locale);

  const handleConfirm = async () => {
    if (isSubmitting) {
      return;
    }
    setIsSubmitting(true);
    try {
      await onTopUpConfirm(selectedPack.totalCredits, paymentTab, selectedPack.code);
      closeModal();
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <>
      <section className="flex flex-col justify-between overflow-hidden rounded-xl border border-border bg-card shadow-sm">
        <div>
          <div className="bg-gradient-to-br from-indigo-600 via-indigo-700 to-slate-900 p-5 text-white">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-indigo-200">
                {t("wallet.availableBalance")}
              </span>
              <span
                data-testid="wallet-plan-badge"
                className="inline-flex items-center gap-1 rounded-md bg-white/15 px-2 py-0.5 text-[11px] font-semibold text-white"
              >
                <Crown className="h-3 w-3 text-amber-300" />
                <span>{t("wallet.planBadge", { planName })}</span>
              </span>
            </div>

            <div className="mt-3 flex items-baseline gap-2">
              <span
                data-testid="wallet-balance"
                className="text-3xl font-bold tracking-tight tabular-nums"
              >
                {formatCredits(balance)}
              </span>
            </div>

            <p className="mt-1.5 text-xs text-indigo-100/90">
              {supportsBroadcast
                ? t("wallet.estBroadcast", { minutes: estimatedMinutes })
                : t("wallet.estOneOnOne", { minutes: estimatedMinutes })}
            </p>

            {/* 3-bucket credit distribution bar (Promo -> Plan -> Top-up) */}
            <div className="mt-4 space-y-2 border-t border-white/15 pt-3">
              <div
                aria-label={t("wallet.bucketsAria")}
                className="flex h-2 w-full overflow-hidden rounded-full bg-white/15"
              >
                {promoCredits > 0 && (
                  <div
                    style={{ width: `${promoPct}%` }}
                    className="bg-amber-400 transition-all"
                    title={t("wallet.promoTitle", { amount: formatCredits(promoCredits) })}
                  />
                )}
                {planCredits > 0 && (
                  <div
                    style={{ width: `${planPct}%` }}
                    className="bg-sky-400 transition-all"
                    title={t("wallet.planTitle", { amount: formatCredits(planCredits) })}
                  />
                )}
                {topupCredits > 0 && (
                  <div
                    style={{ width: `${topupPct}%` }}
                    className="bg-emerald-400 transition-all"
                    title={t("wallet.topupTitle", { amount: formatCredits(topupCredits) })}
                  />
                )}
              </div>

              <div className="grid grid-cols-3 gap-2 text-[11px]">
                <div data-testid="bucket-promo">
                  <div className="flex items-center gap-1 text-indigo-200">
                    <span className="h-2 w-2 rounded-full bg-amber-400" />
                    <span>{t("wallet.promoLabel")}</span>
                  </div>
                  <p className="font-semibold tabular-nums text-white">
                    {formatCredits(promoCredits)}
                  </p>
                  {promoExpiryLabel && promoCredits > 0 && (
                    <p className="text-[10px] text-indigo-200/80">
                      {t("wallet.promoExpiry", { date: promoExpiryLabel })}
                    </p>
                  )}
                </div>

                <div data-testid="bucket-plan">
                  <div className="flex items-center gap-1 text-indigo-200">
                    <span className="h-2 w-2 rounded-full bg-sky-400" />
                    <span>{t("wallet.planLabel")}</span>
                  </div>
                  <p className="font-semibold tabular-nums text-white">
                    {formatCredits(planCredits)}
                  </p>
                  {planExpiryLabel && planCredits > 0 && (
                    <p className="text-[10px] text-indigo-200/80">
                      {t("wallet.planReset", { date: planExpiryLabel })}
                    </p>
                  )}
                </div>

                <div data-testid="bucket-topup">
                  <div className="flex items-center gap-1 text-indigo-200">
                    <span className="h-2 w-2 rounded-full bg-emerald-400" />
                    <span>{t("wallet.topupLabel")}</span>
                  </div>
                  <p className="font-semibold tabular-nums text-white">
                    {formatCredits(topupCredits)}
                  </p>
                  <p className="text-[10px] text-indigo-200/80">{t("wallet.noExpiry")}</p>
                </div>
              </div>
            </div>
          </div>

          <div className="space-y-4 p-5">
            {isLowBalance && (
              <div
                role="alert"
                className="flex items-start gap-2.5 rounded-lg border border-amber-500/30 bg-amber-50 p-3 text-xs text-amber-800"
              >
                <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-amber-600" />
                <div>
                  <p className="font-semibold">
                    {t("wallet.lowBalanceTitle", {
                      threshold: formatCredits(LOW_BALANCE_THRESHOLD_CREDITS),
                    })}
                  </p>
                  <p className="mt-0.5 text-amber-700">{t("wallet.lowBalanceDesc")}</p>
                </div>
              </div>
            )}

            <button
              ref={triggerButtonRef}
              type="button"
              onClick={() => setIsModalOpen(true)}
              className="flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 px-4 text-sm font-semibold text-white shadow-md shadow-indigo-600/20 transition-all hover:opacity-95"
            >
              <Plus className="h-4 w-4" />
              <span>{t("wallet.quickTopupBtn")}</span>
            </button>

            <div className="flex items-center justify-between gap-4 border-t border-border/60 pt-4">
              <div>
                <div className="flex items-center gap-1.5">
                  <p className="text-xs font-semibold text-foreground">Auto Top-up</p>
                  {!allowAutoTopup && (
                    <span className="inline-flex items-center gap-0.5 rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-semibold text-amber-700">
                      <Lock className="h-2.5 w-2.5" />
                      {PLAN_CODE.BUSINESS}+
                    </span>
                  )}
                </div>
                <p className="text-[11px] text-muted-foreground">
                  {t("wallet.autoTopupDesc", {
                    amount: formatCredits(AUTO_TOP_UP_CREDITS),
                    threshold: formatCredits(LOW_BALANCE_THRESHOLD_CREDITS),
                  })}
                </p>
              </div>
              <button
                type="button"
                role="switch"
                disabled={!allowAutoTopup}
                aria-checked={allowAutoTopup ? autoTopUp : false}
                aria-label="Auto Top-up"
                onClick={() => onToggleAutoTopUp(!autoTopUp)}
                className={cn(
                  "relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors",
                  !allowAutoTopup
                    ? "cursor-not-allowed bg-slate-200 opacity-60"
                    : autoTopUp
                      ? "cursor-pointer bg-indigo-600"
                      : "cursor-pointer bg-slate-200"
                )}
              >
                <span
                  className={cn(
                    "pointer-events-none inline-block h-5 w-5 transform rounded-full bg-white shadow transition",
                    allowAutoTopup && autoTopUp ? "translate-x-5" : "translate-x-0"
                  )}
                />
              </button>
            </div>
          </div>
        </div>

        <div className="flex items-center justify-between border-t border-border/60 bg-muted/40 px-5 py-3 text-xs">
          <span className="text-muted-foreground">{t("wallet.deductionPriority")}</span>
          <button
            type="button"
            onClick={onViewBilling}
            className="shrink-0 font-semibold text-primary hover:underline"
          >
            {planCode === PLAN_CODE.FREE ? t("wallet.upgradePlanLink") : t("wallet.manageWalletLink")}
          </button>
        </div>
      </section>

      {isModalOpen && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label={t("wallet.modalTitle")}
          onClick={(e) => {
            if (e.target === e.currentTarget) {
              closeModal();
            }
          }}
          className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
        >
          <div className="w-full max-w-md overflow-hidden rounded-2xl border border-border bg-card shadow-2xl">
            <div className="flex items-center justify-between border-b border-border/70 px-5 py-4">
              <div>
                <h3 className="text-sm font-bold text-foreground">{t("wallet.modalTitle")}</h3>
                {topupBonusPct > 0 && (
                  <p className="text-[11px] font-medium text-emerald-700">
                    {t("wallet.bonusHint", { planName, bonusPct: topupBonusPct })}
                  </p>
                )}
              </div>
              <button
                ref={closeButtonRef}
                type="button"
                aria-label={t("wallet.modalCloseAria")}
                onClick={closeModal}
                className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div className="space-y-4 p-5">
              <div className="grid grid-cols-2 gap-2 rounded-lg bg-muted p-1">
                <button
                  type="button"
                  onClick={() => setPaymentTab("stripe")}
                  className={cn(
                    "rounded-md py-1.5 text-xs font-semibold transition-all",
                    paymentTab === "stripe"
                      ? "bg-card text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {t("wallet.tabStripe")}
                </button>
                <button
                  type="button"
                  onClick={() => setPaymentTab("vietqr")}
                  className={cn(
                    "rounded-md py-1.5 text-xs font-semibold transition-all",
                    paymentTab === "vietqr"
                      ? "bg-card text-foreground shadow-sm"
                      : "text-muted-foreground hover:text-foreground"
                  )}
                >
                  {t("wallet.tabVietqr")}
                </button>
              </div>

              <div>
                <p className="mb-2 text-xs font-semibold text-foreground">
                  {t("wallet.selectPackLabel")}
                </p>
                <div className="grid grid-cols-3 gap-2">
                  {resolvedPacks.map((pack, index) => (
                    <button
                      key={pack.code}
                      type="button"
                      onClick={() => setSelectedIndex(index)}
                      className={cn(
                        "rounded-lg px-2 py-2 text-xs font-bold transition-all",
                        selectedIndex === index
                          ? "border-2 border-indigo-600 bg-indigo-50 text-indigo-700"
                          : "border border-border text-foreground hover:border-indigo-400"
                      )}
                    >
                      <span className="block">{formatCredits(pack.totalCredits)}</span>
                      {pack.bonusCredits > 0 && (
                        <span className="block text-[10px] font-semibold text-emerald-600">
                          +{formatCredits(pack.bonusCredits)} bonus
                        </span>
                      )}
                      <span className="block text-[10px] font-medium opacity-70">
                        ${pack.priceUsd}
                      </span>
                    </button>
                  ))}
                </div>
              </div>

              {paymentTab === "stripe" ? (
                <div className="space-y-1 rounded-xl border border-border bg-muted/50 p-3.5 text-xs text-muted-foreground">
                  <p className="font-semibold text-foreground">{t("wallet.stripeTitle")}</p>
                  <p>
                    {t("wallet.stripeDescPrefix")}{" "}
                    <span className="font-bold text-primary">
                      ${selectedPack.priceUsd.toFixed(2)}
                    </span>{" "}
                    {t("wallet.stripeDescMiddle")}{" "}
                    <span className="font-bold text-primary">
                      {formatCredits(selectedPack.totalCredits)}
                    </span>{" "}
                    {t("wallet.stripeDescSuffix")}
                  </p>
                </div>
              ) : (
                <div className="space-y-2 rounded-xl border border-border bg-muted/50 p-4 text-center">
                  <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-xl bg-indigo-50 text-indigo-600">
                    <QrCode className="h-6 w-6" />
                  </div>
                  <p className="text-xs text-muted-foreground">{t("wallet.vietqrReadyDesc")}</p>
                  <p className="text-xs font-semibold text-foreground">
                    {t("wallet.vietqrRatePrefix")}{" "}
                    <span className="text-primary">
                      {(selectedPack.priceUsd * USD_TO_VND_RATE).toLocaleString(
                        locale === "en" ? "en-US" : "vi-VN"
                      )}{" "}
                      VND
                    </span>
                  </p>
                  <p className="text-[11px] text-muted-foreground">{t("wallet.vietqrHint")}</p>
                </div>
              )}

              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => void handleConfirm()}
                className="inline-flex h-11 w-full items-center justify-center gap-2 rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 text-sm font-semibold text-white shadow-md shadow-indigo-600/20 transition-all hover:opacity-95 disabled:opacity-60"
              >
                {isSubmitting && <Loader2 className="h-4 w-4 animate-spin" />}
                <span>{t("wallet.confirmTopupBtn", { amount: formatCredits(selectedPack.totalCredits) })}</span>
              </button>
            </div>
          </div>
        </div>
      )}
    </>
  );
}
