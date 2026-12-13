"use client";

import React, { useEffect, useState } from "react";
import { adminText } from "@/components/admin/admin-feedback";
import { AdminModalShell } from "@/components/admin/admin-modal-shell";
import { validateAndBuildPromoPayload } from "@/components/admin/promo-form-validation";
import { PromoStripeFields } from "@/components/admin/promo-stripe-fields";
import type {
  AdminCreatePromoPayload,
  AdminDiscountType,
  AdminPromoAppliesTo,
  AdminPromoItem,
  AdminPromoType,
  AdminStripeCouponDuration,
  AdminUpdatePromoPayload,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

function toLocalDatetimeInput(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

interface PromoFormModalProps {
  isOpen: boolean;
  promo: AdminPromoItem | null;
  serverError?: string | null;
  isSubmitting?: boolean;
  onClose: () => void;
  onCreate: (payload: AdminCreatePromoPayload) => void | Promise<void>;
  onUpdate: (promoId: string, payload: AdminUpdatePromoPayload) => void | Promise<void>;
}

export function PromoFormModal({
  isOpen,
  promo,
  serverError = null,
  isSubmitting = false,
  onClose,
  onCreate,
  onUpdate,
}: PromoFormModalProps) {
  const t = useDomainTranslator(adminMessages);
  const isEdit = promo !== null;
  const isStripePromo = promo ? promo.promoType === "STRIPE_DISCOUNT" : false;

  const [code, setCode] = useState("");
  const [promoType, setPromoType] = useState<AdminPromoType>("CREDIT_GRANT");
  const [creditAmount, setCreditAmount] = useState("");
  const [discountType, setDiscountType] = useState<AdminDiscountType>("PERCENT");
  const [discountValue, setDiscountValue] = useState("20");
  const [appliesTo, setAppliesTo] = useState<AdminPromoAppliesTo>("BOTH");
  const [minAmountUsd, setMinAmountUsd] = useState("");
  const [duration, setDuration] = useState<AdminStripeCouponDuration>("once");
  const [durationInMonths, setDurationInMonths] = useState("3");
  const [maxRedemptions, setMaxRedemptions] = useState("");
  const [expiresAt, setExpiresAt] = useState("");
  const [clearExpiresAt, setClearExpiresAt] = useState(false);
  const [isActive, setIsActive] = useState(true);
  const [reason, setReason] = useState("");
  const [error, setError] = useLocalizedMessage();

  useEffect(() => {
    if (!isOpen) return;
    if (promo) {
      setCode(promo.code);
      setPromoType(promo.promoType === "STRIPE_DISCOUNT" ? "STRIPE_DISCOUNT" : "CREDIT_GRANT");
      setCreditAmount(String(promo.creditAmount));
      setMaxRedemptions(String(promo.maxRedemptions));
      setExpiresAt(toLocalDatetimeInput(promo.expiresAt));
      setClearExpiresAt(false);
      setIsActive(promo.isActive);
    } else {
      setCode("");
      setPromoType("CREDIT_GRANT");
      setCreditAmount("50");
      setDiscountType("PERCENT");
      setDiscountValue("20");
      setAppliesTo("BOTH");
      setMinAmountUsd("");
      setDuration("once");
      setDurationInMonths("3");
      setMaxRedemptions("100");
      setExpiresAt("");
      setClearExpiresAt(false);
      setIsActive(true);
    }
    setReason("");
    setError(null);
  }, [isOpen, promo, setError]);

  const handleSubmit = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;

    const result = validateAndBuildPromoPayload(
      {
        code,
        promoType,
        creditAmount,
        discountType,
        discountValue,
        appliesTo,
        minAmountUsd,
        duration,
        durationInMonths,
        maxRedemptions,
        expiresAt,
        clearExpiresAt,
        isActive,
        reason,
      },
      promo
    );
    if (!result.ok) {
      setError(adminText(result.errorKey, result.errorParams));
      return;
    }
    setError(null);
    if (result.mode === "update") {
      void onUpdate(result.promoId, result.payload);
    } else {
      void onCreate(result.payload);
    }
  };

  return (
    <AdminModalShell
      isOpen={isOpen}
      titleId="promo-form-modal-title"
      title={
        promo
          ? `${t("promos.formModal.editTitle")}: ${promo.code}`
          : t("promos.formModal.createTitle")
      }
      submitLabel={
        isEdit ? t("promos.formModal.editSubmit") : t("promos.formModal.createSubmit")
      }
      isSubmitting={isSubmitting}
      error={error ?? serverError}
      onClose={onClose}
      onSubmit={handleSubmit}
    >
      {!isEdit && (
        <>
          <div>
            <label htmlFor="promo-type-select" className="block text-xs font-semibold text-slate-700">
              {t("promos.formModal.promoTypeLabel")}
            </label>
            <select
              id="promo-type-select"
              value={promoType}
              onChange={(e) => setPromoType(e.target.value as AdminPromoType)}
              disabled={isSubmitting}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
            >
              <option value="CREDIT_GRANT">{t("promos.formModal.typeCreditGrant")}</option>
              <option value="STRIPE_DISCOUNT">{t("promos.formModal.typeStripeDiscount")}</option>
            </select>
          </div>

          <div>
            <label htmlFor="promo-code-input" className="block text-xs font-semibold text-slate-700">
              {t("promos.formModal.codeLabel")}
            </label>
            <input
              id="promo-code-input"
              type="text"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder={t("promos.formModal.codePlaceholder")}
              disabled={isSubmitting}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 font-mono text-xs uppercase focus:border-indigo-500 focus:outline-none"
            />
          </div>
        </>
      )}

      {!isEdit && promoType === "STRIPE_DISCOUNT" && (
        <PromoStripeFields
          discountType={discountType}
          discountValue={discountValue}
          appliesTo={appliesTo}
          minAmountUsd={minAmountUsd}
          duration={duration}
          durationInMonths={durationInMonths}
          disabled={isSubmitting}
          onDiscountTypeChange={setDiscountType}
          onDiscountValueChange={setDiscountValue}
          onAppliesToChange={setAppliesTo}
          onMinAmountUsdChange={setMinAmountUsd}
          onDurationChange={setDuration}
          onDurationInMonthsChange={setDurationInMonths}
        />
      )}

      {isEdit && isStripePromo && (
        <p className="rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800">
          {t("promos.formModal.stripeEditNotice")}
        </p>
      )}

      {!(isEdit && isStripePromo) && (
        <>
          <div className={promoType === "STRIPE_DISCOUNT" ? "" : "grid grid-cols-2 gap-3"}>
            {promoType === "CREDIT_GRANT" && (
              <div>
                <label
                  htmlFor="promo-credits-input"
                  className="block text-xs font-semibold text-slate-700"
                >
                  {t("promos.formModal.creditAmountLabel")}
                </label>
                <input
                  id="promo-credits-input"
                  type="number"
                  step="0.01"
                  value={creditAmount}
                  onChange={(e) => setCreditAmount(e.target.value)}
                  disabled={isSubmitting}
                  className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>
            )}
            <div>
              <label htmlFor="promo-max-input" className="block text-xs font-semibold text-slate-700">
                {t("promos.formModal.maxRedemptionsLabel")}
              </label>
              <input
                id="promo-max-input"
                type="number"
                value={maxRedemptions}
                onChange={(e) => setMaxRedemptions(e.target.value)}
                disabled={isSubmitting}
                className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>
          </div>

          <div>
            <label htmlFor="promo-expiry-input" className="block text-xs font-semibold text-slate-700">
              {t("promos.formModal.expiresAtLabel")}
            </label>
            <input
              id="promo-expiry-input"
              type="datetime-local"
              value={clearExpiresAt ? "" : expiresAt}
              onChange={(e) => {
                setClearExpiresAt(false);
                setExpiresAt(e.target.value);
              }}
              disabled={isSubmitting || clearExpiresAt}
              className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-1.5 text-xs focus:border-indigo-500 focus:outline-none disabled:opacity-50"
            />
          </div>

          {isEdit && promo?.expiresAt && (
            <label className="flex items-center gap-2 text-xs text-slate-700">
              <input
                type="checkbox"
                checked={clearExpiresAt}
                onChange={(e) => setClearExpiresAt(e.target.checked)}
                disabled={isSubmitting}
                className="rounded border-border"
              />
              <span>{t("promos.formModal.clearExpiryLabel")}</span>
            </label>
          )}
        </>
      )}

      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={isActive}
          onChange={(e) => setIsActive(e.target.checked)}
          disabled={isSubmitting}
          className="rounded border-border"
        />
        <span>{t("promos.formModal.isActiveLabel")}</span>
      </label>

      <div>
        <label htmlFor="promo-reason-input" className="block text-xs font-semibold text-slate-700">
          {t("confirmModal.reasonLabel")}
        </label>
        <textarea
          id="promo-reason-input"
          rows={2}
          value={reason}
          onChange={(e) => setReason(e.target.value)}
          placeholder={t("confirmModal.reasonPlaceholder")}
          disabled={isSubmitting}
          className="mt-1 w-full rounded-xl border border-border bg-white px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
        />
      </div>
    </AdminModalShell>
  );
}
