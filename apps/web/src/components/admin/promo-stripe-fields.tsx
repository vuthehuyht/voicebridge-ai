"use client";

import React from "react";
import type {
  AdminDiscountType,
  AdminPromoAppliesTo,
  AdminStripeCouponDuration,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

interface PromoStripeFieldsProps {
  discountType: AdminDiscountType;
  discountValue: string;
  appliesTo: AdminPromoAppliesTo;
  minAmountUsd: string;
  duration: AdminStripeCouponDuration;
  durationInMonths: string;
  disabled: boolean;
  onDiscountTypeChange: (value: AdminDiscountType) => void;
  onDiscountValueChange: (value: string) => void;
  onAppliesToChange: (value: AdminPromoAppliesTo) => void;
  onMinAmountUsdChange: (value: string) => void;
  onDurationChange: (value: AdminStripeCouponDuration) => void;
  onDurationInMonthsChange: (value: string) => void;
}

export function PromoStripeFields({
  discountType,
  discountValue,
  appliesTo,
  minAmountUsd,
  duration,
  durationInMonths,
  disabled,
  onDiscountTypeChange,
  onDiscountValueChange,
  onAppliesToChange,
  onMinAmountUsdChange,
  onDurationChange,
  onDurationInMonthsChange,
}: PromoStripeFieldsProps) {
  const t = useDomainTranslator(adminMessages);

  return (
    <div className="space-y-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="promo-discount-type" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.discountTypeLabel")}
          </label>
          <select
            id="promo-discount-type"
            value={discountType}
            onChange={(e) => onDiscountTypeChange(e.target.value as AdminDiscountType)}
            disabled={disabled}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          >
            <option value="PERCENT">{t("promos.formModal.discountPercent")}</option>
            <option value="AMOUNT_USD">{t("promos.formModal.discountUsd")}</option>
          </select>
        </div>
        <div>
          <label htmlFor="promo-discount-value" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.discountValueLabel")}
          </label>
          <input
            id="promo-discount-value"
            type="number"
            step="0.01"
            value={discountValue}
            onChange={(e) => onDiscountValueChange(e.target.value)}
            disabled={disabled}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <label htmlFor="promo-applies-to" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.appliesToLabel")}
          </label>
          <select
            id="promo-applies-to"
            value={appliesTo}
            onChange={(e) => {
              const next = e.target.value as AdminPromoAppliesTo;
              onAppliesToChange(next);
              if (next !== "SUBSCRIPTION") onDurationChange("once");
            }}
            disabled={disabled}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          >
            <option value="BOTH">{t("promos.formModal.appliesBoth")}</option>
            <option value="SUBSCRIPTION">{t("promos.formModal.appliesSubscription")}</option>
            <option value="TOPUP">{t("promos.formModal.appliesTopup")}</option>
          </select>
        </div>
        <div>
          <label htmlFor="promo-min-amount" className="block text-xs font-semibold text-slate-700">
            {t("promos.formModal.minAmountLabel")}
          </label>
          <input
            id="promo-min-amount"
            type="number"
            step="0.01"
            value={minAmountUsd}
            onChange={(e) => onMinAmountUsdChange(e.target.value)}
            placeholder="0.00"
            disabled={disabled}
            className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
          />
        </div>
      </div>

      {appliesTo === "SUBSCRIPTION" && (
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label htmlFor="promo-duration" className="block text-xs font-semibold text-slate-700">
              {t("promos.formModal.durationLabel")}
            </label>
            <select
              id="promo-duration"
              value={duration}
              onChange={(e) => onDurationChange(e.target.value as AdminStripeCouponDuration)}
              disabled={disabled}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
            >
              <option value="once">{t("promos.formModal.durationOnce")}</option>
              <option value="repeating">{t("promos.formModal.durationRepeating")}</option>
            </select>
          </div>
          {duration === "repeating" && (
            <div>
              <label htmlFor="promo-duration-months" className="block text-xs font-semibold text-slate-700">
                {t("promos.formModal.durationMonthsLabel")}
              </label>
              <input
                id="promo-duration-months"
                type="number"
                min={1}
                max={12}
                value={durationInMonths}
                onChange={(e) => onDurationInMonthsChange(e.target.value)}
                disabled={disabled}
                className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>
          )}
        </div>
      )}
    </div>
  );
}
