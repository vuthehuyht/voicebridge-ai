import { isValidAuditReason, parseRequiredNumber } from "@/components/admin/admin-modal-shell";
import type {
  AdminCreatePromoPayload,
  AdminDiscountType,
  AdminPromoAppliesTo,
  AdminPromoItem,
  AdminPromoType,
  AdminStripeCouponDuration,
  AdminUpdatePromoPayload,
} from "@/lib/admin-api";
import type { AdminMessageKey } from "@/lib/i18n/messages/admin";
import type { TranslationParams } from "@/lib/i18n/types";

const PROMO_CODE_RE = /^[A-Za-z0-9_-]{3,32}$/;

export interface PromoFormValues {
  code: string;
  promoType: AdminPromoType;
  creditAmount: string;
  discountType: AdminDiscountType;
  discountValue: string;
  appliesTo: AdminPromoAppliesTo;
  minAmountUsd: string;
  duration: AdminStripeCouponDuration;
  durationInMonths: string;
  maxRedemptions: string;
  expiresAt: string;
  clearExpiresAt: boolean;
  isActive: boolean;
  reason: string;
}

export type ValidatedPromoSubmission =
  | { ok: false; errorKey: AdminMessageKey; errorParams?: TranslationParams }
  | { ok: true; mode: "update"; promoId: string; payload: AdminUpdatePromoPayload }
  | { ok: true; mode: "create"; payload: AdminCreatePromoPayload };

interface StripeDiscountFields {
  discountValue: number;
  minAmountUsd: number | null;
  durationInMonths: number | null;
}

function parseStripeDiscountFields(values: PromoFormValues): StripeDiscountFields | null {
  const discountValue = parseRequiredNumber(values.discountValue);
  const validPercent =
    values.discountType === "PERCENT" && discountValue > 0 && discountValue <= 100;
  const validAmount =
    values.discountType === "AMOUNT_USD" && discountValue > 0 && discountValue <= 10_000;
  if (!Number.isFinite(discountValue) || (!validPercent && !validAmount)) return null;

  let minAmountUsd: number | null = null;
  if (values.minAmountUsd.trim()) {
    minAmountUsd = parseRequiredNumber(values.minAmountUsd);
    if (!Number.isFinite(minAmountUsd) || minAmountUsd < 0) return null;
  }

  let durationInMonths: number | null = null;
  if (values.appliesTo === "SUBSCRIPTION" && values.duration === "repeating") {
    durationInMonths = parseRequiredNumber(values.durationInMonths);
    if (!Number.isInteger(durationInMonths) || durationInMonths < 1 || durationInMonths > 12) {
      return null;
    }
  }
  return { discountValue, minAmountUsd, durationInMonths };
}

// Check order (code -> numbers -> used-count floor -> reason -> expiry) matches the
// pre-STRIPE_DISCOUNT form so admins see the same first error as before. Errors are returned
// as dictionary keys so the modal translates them at display time and follows VI/EN switches.
export function validateAndBuildPromoPayload(
  values: PromoFormValues,
  promo: AdminPromoItem | null
): ValidatedPromoSubmission {
  const isEdit = promo !== null;
  const cleanedReason = values.reason.trim();

  // Stripe discount terms are immutable once provisioned; only the active flag can change.
  if (promo?.promoType === "STRIPE_DISCOUNT") {
    if (!isValidAuditReason(cleanedReason)) {
      return { ok: false, errorKey: "confirmModal.reasonErrorLength" };
    }
    return {
      ok: true,
      mode: "update",
      promoId: promo.id,
      payload: { isActive: values.isActive, reason: cleanedReason },
    };
  }

  const cleanedCode = values.code.trim().toUpperCase();
  if (!isEdit && !PROMO_CODE_RE.test(cleanedCode)) {
    return { ok: false, errorKey: "promos.formModal.invalidCode" };
  }

  const isStripeCreate = !isEdit && values.promoType === "STRIPE_DISCOUNT";
  const parsedCredits = parseRequiredNumber(values.creditAmount);
  const parsedMax = parseRequiredNumber(values.maxRedemptions);
  const validCredits = isStripeCreate || (Number.isFinite(parsedCredits) && parsedCredits > 0);
  if (!validCredits || !Number.isInteger(parsedMax) || parsedMax < 1 || parsedMax > 1_000_000) {
    return { ok: false, errorKey: "promos.formModal.invalidNumbers" };
  }
  if (promo && parsedMax < promo.redemptionsCount) {
    return {
      ok: false,
      errorKey: "promos.formModal.minRedemptionsError",
      errorParams: { used: promo.redemptionsCount },
    };
  }

  const stripeFields = isStripeCreate ? parseStripeDiscountFields(values) : null;
  if (isStripeCreate && !stripeFields) {
    return { ok: false, errorKey: "promos.formModal.invalidStripeFields" };
  }

  if (!isValidAuditReason(cleanedReason)) {
    return { ok: false, errorKey: "confirmModal.reasonErrorLength" };
  }

  const effectiveClearExpiry =
    values.clearExpiresAt || (isEdit && Boolean(promo?.expiresAt) && !values.expiresAt.trim());
  let isoExpiry: string | null = null;
  if (!effectiveClearExpiry && values.expiresAt.trim()) {
    const parsedDate = new Date(values.expiresAt);
    if (Number.isNaN(parsedDate.getTime())) {
      return { ok: false, errorKey: "promos.formModal.invalidExpiry" };
    }
    isoExpiry = parsedDate.toISOString();
  }

  if (stripeFields) {
    return {
      ok: true,
      mode: "create",
      payload: {
        code: cleanedCode,
        promoType: "STRIPE_DISCOUNT",
        discountType: values.discountType,
        discountValue: stripeFields.discountValue,
        appliesTo: values.appliesTo,
        minAmountUsd: stripeFields.minAmountUsd,
        duration: values.appliesTo === "SUBSCRIPTION" ? values.duration : "once",
        durationInMonths: stripeFields.durationInMonths,
        maxRedemptions: parsedMax,
        expiresAt: isoExpiry,
        isActive: values.isActive,
        reason: cleanedReason,
      },
    };
  }

  if (promo) {
    return {
      ok: true,
      mode: "update",
      promoId: promo.id,
      payload: {
        creditAmount: parsedCredits,
        maxRedemptions: parsedMax,
        expiresAt: isoExpiry,
        clearExpiresAt: effectiveClearExpiry,
        isActive: values.isActive,
        reason: cleanedReason,
      },
    };
  }
  return {
    ok: true,
    mode: "create",
    payload: {
      code: cleanedCode,
      creditAmount: parsedCredits,
      maxRedemptions: parsedMax,
      expiresAt: isoExpiry,
      isActive: values.isActive,
      reason: cleanedReason,
    },
  };
}
