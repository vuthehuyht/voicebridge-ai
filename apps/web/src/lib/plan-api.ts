import { apiRequest } from "./api-client";
import { ERROR_CODES } from "./errors/error-codes";

export const PLAN_CODE = {
  FREE: "FREE",
  PRO: "PRO",
  BUSINESS: "BUSINESS",
  ENTERPRISE: "ENTERPRISE",
} as const;
export type PlanCode = (typeof PLAN_CODE)[keyof typeof PLAN_CODE];

export const CREDIT_PACK_CODE = {
  PACK_S: "PACK_S",
  PACK_M: "PACK_M",
  PACK_L: "PACK_L",
} as const;
export type CreditPackCode = (typeof CREDIT_PACK_CODE)[keyof typeof CREDIT_PACK_CODE];

/** Backend error codes of the plan change routes (checkout, downgrade). */
export const PLAN_CHANGE_ERROR_CODE = {
  PLAN_DOWNGRADE_REQUIRES_SCHEDULE: ERROR_CODES.PLAN_DOWNGRADE_REQUIRES_SCHEDULE,
  PLAN_DOWNGRADE_NOT_AVAILABLE: ERROR_CODES.PLAN_DOWNGRADE_NOT_AVAILABLE,
  PLAN_STRIPE_PRICE_NOT_CONFIGURED: ERROR_CODES.PLAN_STRIPE_PRICE_NOT_CONFIGURED,
} as const;

export const SUBSCRIPTION_STATUS = {
  ACTIVE: "ACTIVE",
  PAST_DUE: "PAST_DUE",
  CANCELLED: "CANCELLED",
} as const;
export type SubscriptionStatus =
  (typeof SUBSCRIPTION_STATUS)[keyof typeof SUBSCRIPTION_STATUS];

export const ROOM_MODE = {
  ONE_ON_1: "1_ON_1",
  BROADCAST: "BROADCAST",
} as const;
export type RoomModeEntitlement = (typeof ROOM_MODE)[keyof typeof ROOM_MODE];

export const BRANDING_LEVEL = {
  NONE: "NONE",
  CUSTOM_LOGO: "CUSTOM_LOGO",
  WHITE_LABEL: "WHITE_LABEL",
} as const;
export type BrandingLevel = (typeof BRANDING_LEVEL)[keyof typeof BRANDING_LEVEL];

export const AI_SUMMARY_LEVEL = {
  NONE: "NONE",
  SOURCE_ONLY: "SOURCE_ONLY",
  MULTILINGUAL: "MULTILINGUAL",
} as const;
export type AiSummaryLevel = (typeof AI_SUMMARY_LEVEL)[keyof typeof AI_SUMMARY_LEVEL];

export const ANALYTICS_LEVEL = {
  BASIC: "BASIC",
  DETAILED_CSV: "DETAILED_CSV",
  DETAILED_PDF: "DETAILED_PDF",
} as const;
export type AnalyticsLevel = (typeof ANALYTICS_LEVEL)[keyof typeof ANALYTICS_LEVEL];

export interface PlanEntitlements {
  allowedRoomModes: RoomModeEntitlement[];
  maxTargetLangs: number;
  maxListeners: number;
  maxConcurrentRooms: number;
  maxRoomDurationMinutes: number | null;
  allowRoomPasscode: boolean;
  allowScheduledRooms: boolean;
  maxSpeakersPerRoom: number;
  brandingLevel: BrandingLevel;
  allowTts: boolean;
  allowTtsVoiceSelection: boolean;
  allowProfanityFilter: boolean;
  transcriptRetentionDays: number;
  exportFormats: string[];
  allowListenerDownload: boolean;
  aiSummaryLevel: AiSummaryLevel;
  analyticsLevel: AnalyticsLevel;
  allowAutoDegradeTts: boolean;
  allowAutoTopup: boolean;
  allowVatInvoice: boolean;
}

export interface PlanItem {
  code: string;
  name: string;
  priceUsd: string;
  monthlyCredits: string;
  topupBonusPct: number;
  entitlements: PlanEntitlements;
  sortOrder: number;
}

export interface PlanListResponse {
  plans: PlanItem[];
}

export interface CreditPackItem {
  code: string;
  name: string;
  priceUsd: string;
  baseCredits: string;
  bonusPct: number;
  bonusCredits: string;
  totalCredits: string;
  sortOrder: number;
}

export interface CreditPackListResponse {
  planCode: string;
  topupBonusPct: number;
  packs: CreditPackItem[];
}

export interface SubscriptionSummary {
  planCode: string;
  planName: string;
  status: string;
  paymentProvider: string;
  currentPeriodEnd: string | null;
  cancelAtPeriodEnd: boolean;
}

export interface SubscriptionDetail extends SubscriptionSummary {
  currentPeriodStart: string | null;
  pastDueSince: string | null;
  scheduledPlanCode: string | null;
  entitlements: PlanEntitlements;
}

export const DEFAULT_FREE_ENTITLEMENTS: PlanEntitlements = {
  allowedRoomModes: [ROOM_MODE.ONE_ON_1],
  maxTargetLangs: 1,
  maxListeners: 2,
  maxConcurrentRooms: 1,
  maxRoomDurationMinutes: 15,
  allowRoomPasscode: false,
  allowScheduledRooms: false,
  maxSpeakersPerRoom: 1,
  brandingLevel: BRANDING_LEVEL.NONE,
  allowTts: false,
  allowTtsVoiceSelection: false,
  allowProfanityFilter: false,
  transcriptRetentionDays: 7,
  exportFormats: [],
  allowListenerDownload: false,
  aiSummaryLevel: AI_SUMMARY_LEVEL.NONE,
  analyticsLevel: ANALYTICS_LEVEL.BASIC,
  allowAutoDegradeTts: false,
  allowAutoTopup: false,
  allowVatInvoice: false,
};

/** Public catalog of the 4 fixed subscription plans and their feature entitlements. */
export function listPlans(): Promise<PlanListResponse> {
  return apiRequest<PlanListResponse>("/api/v1/plans", {
    method: "GET",
    skipAuthRefresh: true,
  });
}

/** Fixed top-up credit packs with bonus credits calculated for the authenticated host's plan. */
export function listCreditPacks(): Promise<CreditPackListResponse> {
  return apiRequest<CreditPackListResponse>("/api/v1/credit-packs", {
    method: "GET",
    auth: true,
  });
}

/** Authenticated host's active subscription, billing period, and entitlements. */
export function getMySubscription(): Promise<SubscriptionDetail> {
  return apiRequest<SubscriptionDetail>("/api/v1/subscriptions/me", {
    method: "GET",
    auth: true,
  });
}

/** Schedule subscription cancellation at the end of the current billing period. */
export function cancelMySubscription(): Promise<SubscriptionDetail> {
  return apiRequest<SubscriptionDetail>("/api/v1/subscriptions/cancel", {
    method: "POST",
    auth: true,
  });
}

/**
 * Schedule a downgrade to a lower paid plan. The current plan stays active until the period
 * ends; the next renewal bills and activates the scheduled plan (no proration).
 */
export function scheduleSubscriptionDowngrade(planCode: string): Promise<SubscriptionDetail> {
  return apiRequest<SubscriptionDetail>("/api/v1/subscriptions/downgrade", {
    method: "POST",
    auth: true,
    body: JSON.stringify({ planCode }),
  });
}

/** Withdraw a scheduled downgrade; the current plan keeps renewing. */
export function cancelScheduledDowngrade(): Promise<SubscriptionDetail> {
  return apiRequest<SubscriptionDetail>("/api/v1/subscriptions/downgrade", {
    method: "DELETE",
    auth: true,
  });
}

export type PaymentProvider = "STRIPE" | "VIETQR";

export interface SubscriptionCheckoutResponse {
  sessionId: string | null;
  checkoutUrl: string | null;
  transactionId: string;
  provider: string;
  amountUsd: string;
  creditsGranted: string;
  bonusCredits: string;
  txCode?: string | null;
  qrCodeDataUrl?: string | null;
  qrPayload?: string | null;
  amountVnd?: number | null;
  exchangeRate?: number | null;
  bankName?: string | null;
  bankBin?: string | null;
  accountNumber?: string | null;
  accountName?: string | null;
  expiresAt?: string | null;
}

/** Create a Stripe or VietQR Checkout Session to subscribe/upgrade to a fixed monthly plan. */
export function createSubscriptionCheckout(
  planCode: string,
  options?: {
    provider?: PaymentProvider;
    promoCode?: string;
    successUrl?: string;
    cancelUrl?: string;
  }
): Promise<SubscriptionCheckoutResponse> {
  return apiRequest<SubscriptionCheckoutResponse>("/api/v1/subscriptions/checkout", {
    method: "POST",
    auth: true,
    body: JSON.stringify({
      planCode,
      provider: options?.provider ?? "STRIPE",
      ...(options?.promoCode?.trim() ? { promoCode: options.promoCode.trim().toUpperCase() } : {}),
      ...(options?.successUrl ? { successUrl: options.successUrl } : {}),
      ...(options?.cancelUrl ? { cancelUrl: options.cancelUrl } : {}),
    }),
  });
}
