import { apiRequest } from "./api-client";

export type RoomModeEntitlement = "1_ON_1" | "BROADCAST";
export type BrandingLevel = "NONE" | "CUSTOM_LOGO" | "WHITE_LABEL";
export type AiSummaryLevel = "NONE" | "SOURCE_ONLY" | "MULTILINGUAL";
export type AnalyticsLevel = "BASIC" | "DETAILED_CSV" | "DETAILED_PDF";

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
  maxCustomVocabs: number;
  maxTermsPerVocab: number;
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
  allowedRoomModes: ["1_ON_1"],
  maxTargetLangs: 1,
  maxListeners: 2,
  maxConcurrentRooms: 1,
  maxRoomDurationMinutes: 15,
  allowRoomPasscode: false,
  allowScheduledRooms: false,
  maxSpeakersPerRoom: 1,
  brandingLevel: "NONE",
  allowTts: false,
  allowTtsVoiceSelection: false,
  allowProfanityFilter: false,
  maxCustomVocabs: 0,
  maxTermsPerVocab: 0,
  transcriptRetentionDays: 7,
  exportFormats: [],
  allowListenerDownload: false,
  aiSummaryLevel: "NONE",
  analyticsLevel: "BASIC",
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
