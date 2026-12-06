import { apiErrorMessage } from "./api-base";
import { billingMessages } from "./i18n/messages/billing";
import { translateFromDictionary } from "./i18n/translate";
import { DEFAULT_LOCALE, type Locale } from "./i18n/types";
import {
  AI_SUMMARY_LEVEL,
  ANALYTICS_LEVEL,
  BRANDING_LEVEL,
  ROOM_MODE,
  SUBSCRIPTION_STATUS,
  type AiSummaryLevel,
  type CreditPackItem,
  type PlanItem,
} from "./plan-api";

export type ComparisonCellValue = boolean | string;

export interface PlanComparisonGroup {
  group: string;
  rows: {
    label: string;
    values: ComparisonCellValue[];
  }[];
}

export interface PlanBadgeStyle {
  label: string;
  className: string;
}

const PLAN_BADGE_STYLES: Record<string, PlanBadgeStyle> = {
  FREE: { label: "Free", className: "bg-slate-100 text-slate-700" },
  PRO: { label: "Pro", className: "bg-indigo-50 text-indigo-700" },
  BUSINESS: { label: "Business", className: "bg-violet-50 text-violet-700" },
  ENTERPRISE: { label: "Enterprise", className: "bg-amber-50 text-amber-700" },
};

/** Returns the badge label/color for a plan code, falling back to FREE styling if unrecognized. */
export function getPlanBadgeStyle(planCode?: string | null): PlanBadgeStyle {
  if (!planCode) {
    return PLAN_BADGE_STYLES.FREE;
  }
  return PLAN_BADGE_STYLES[planCode] ?? PLAN_BADGE_STYLES.FREE;
}

/** Returns a new array of plans ordered ascending by sortOrder. */
export function sortPlansByOrder(plans: PlanItem[]): PlanItem[] {
  return [...plans].sort((a, b) => a.sortOrder - b.sortOrder);
}

/** Returns a new array of credit packs ordered ascending by sortOrder. */
export function sortCreditPacksByOrder(packs: CreditPackItem[]): CreditPackItem[] {
  return [...packs].sort((a, b) => a.sortOrder - b.sortOrder);
}

/** Builds localized feature bullet points directly from a plan's DB entitlements. */
export function summarizePlanFeatures(
  plan: PlanItem,
  locale: Locale = DEFAULT_LOCALE
): string[] {
  const t = (key: keyof typeof billingMessages.vi, params?: Record<string, string | number>) =>
    translateFromDictionary(billingMessages, locale, key, params);
  const ent = plan.entitlements;
  const modes = ent.allowedRoomModes.includes(ROOM_MODE.BROADCAST)
    ? t("planDisplay.modeBoth")
    : t("planDisplay.modeOneOnOneOnly");
  const maxMinSuffix = ent.maxRoomDurationMinutes
    ? t("planDisplay.summaryMaxMin", { minutes: ent.maxRoomDurationMinutes })
    : "";
  const formatsSuffix =
    ent.exportFormats.length > 0
      ? ` (${ent.exportFormats.map((f) => `.${f}`).join(", ")})`
      : "";

  const features: string[] = [
    t("planDisplay.summaryLine1", {
      modes,
      langs: ent.maxTargetLangs,
      listeners: ent.maxListeners.toLocaleString(locale === "en" ? "en-US" : "vi-VN"),
    }),
    t("planDisplay.summaryLine2", { rooms: ent.maxConcurrentRooms, maxMinSuffix }),
    ent.allowTts ? t("planDisplay.ttsSupported") : t("planDisplay.ttsTextOnly"),
    t("planDisplay.retentionLine", {
      days: ent.transcriptRetentionDays,
      formatsSuffix,
    }),
  ];

  if (ent.aiSummaryLevel !== AI_SUMMARY_LEVEL.NONE) {
    features.push(
      ent.aiSummaryLevel === AI_SUMMARY_LEVEL.MULTILINGUAL
        ? t("planDisplay.aiMultilingual")
        : t("planDisplay.aiSourceOnly")
    );
  }
  if (ent.allowAutoTopup) {
    features.push(t("planDisplay.autoTopupFeature"));
  }
  if (ent.allowVatInvoice) {
    features.push(t("planDisplay.vatInvoiceFeature"));
  }

  return features;
}

function formatBrandingLevel(
  level: PlanItem["entitlements"]["brandingLevel"],
  locale: Locale
): ComparisonCellValue {
  if (level === BRANDING_LEVEL.WHITE_LABEL) {
    return "Full White-label";
  }
  if (level === BRANDING_LEVEL.CUSTOM_LOGO) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.brandingCustomLogo");
  }
  return false;
}

function formatVocabEntitlement(maxVocabs: number, maxTerms: number, locale: Locale): string {
  if (maxVocabs <= 0) {
    return "0";
  }
  if (maxVocabs >= 100) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.vocabUnlimited");
  }
  return translateFromDictionary(billingMessages, locale, "planDisplay.vocabLimited", {
    maxVocabs,
    maxTerms,
  });
}

function formatExportFormats(formats: string[], locale: Locale): string {
  if (formats.length === 0) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.exportOnlineOnly");
  }
  return formats.map((fmt) => `.${fmt}`).join(", ");
}

function formatAiSummaryLevel(
  level: PlanItem["entitlements"]["aiSummaryLevel"],
  locale: Locale
): ComparisonCellValue {
  if (level === AI_SUMMARY_LEVEL.MULTILINGUAL) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.aiCellMultilingual");
  }
  if (level === AI_SUMMARY_LEVEL.SOURCE_ONLY) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.aiCellSourceOnly");
  }
  return false;
}

function formatAnalyticsLevel(
  level: PlanItem["entitlements"]["analyticsLevel"],
  locale: Locale
): string {
  if (level === ANALYTICS_LEVEL.DETAILED_PDF) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.analyticsDetailedPdf");
  }
  if (level === ANALYTICS_LEVEL.DETAILED_CSV) {
    return translateFromDictionary(billingMessages, locale, "planDisplay.analyticsDetailedCsv");
  }
  return translateFromDictionary(billingMessages, locale, "planDisplay.analyticsBasic");
}

/** Builds the public pricing comparison matrix dynamically from API plans. */
export function buildComparisonGroupsFromPlans(
  plans: PlanItem[],
  locale: Locale = DEFAULT_LOCALE
): PlanComparisonGroup[] {
  const t = (key: keyof typeof billingMessages.vi, params?: Record<string, string | number>) =>
    translateFromDictionary(billingMessages, locale, key, params);
  const ordered = sortPlansByOrder(plans);
  return [
    {
      group: t("planDisplay.groupRooms"),
      rows: [
        {
          label: t("planDisplay.rowModes"),
          values: ordered.map((p) =>
            p.entitlements.allowedRoomModes.includes(ROOM_MODE.BROADCAST)
              ? "1-on-1 & Broadcast"
              : "1-on-1"
          ),
        },
        {
          label: t("planDisplay.rowTargetLangs"),
          values: ordered.map((p) => String(p.entitlements.maxTargetLangs)),
        },
        {
          label: t("planDisplay.rowMaxListeners"),
          values: ordered.map((p) =>
            p.entitlements.maxListeners.toLocaleString(locale === "en" ? "en-US" : "vi-VN")
          ),
        },
        {
          label: t("planDisplay.rowConcurrentRooms"),
          values: ordered.map((p) =>
            p.entitlements.maxRoomDurationMinutes
              ? t("planDisplay.rowConcurrentMaxMin", {
                  rooms: p.entitlements.maxConcurrentRooms,
                  minutes: p.entitlements.maxRoomDurationMinutes,
                })
              : String(p.entitlements.maxConcurrentRooms)
          ),
        },
        {
          label: t("planDisplay.rowPasscodeSchedule"),
          values: ordered.map(
            (p) => p.entitlements.allowRoomPasscode && p.entitlements.allowScheduledRooms
          ),
        },
        {
          label: t("planDisplay.rowMaxSpeakers"),
          values: ordered.map((p) => String(p.entitlements.maxSpeakersPerRoom)),
        },
        {
          label: t("planDisplay.rowBranding"),
          values: ordered.map((p) => formatBrandingLevel(p.entitlements.brandingLevel, locale)),
        },
      ],
    },
    {
      group: t("planDisplay.groupAi"),
      rows: [
        {
          label: t("planDisplay.rowTts"),
          values: ordered.map((p) => p.entitlements.allowTts),
        },
        {
          label: t("planDisplay.rowVoiceSelection"),
          values: ordered.map((p) => p.entitlements.allowTtsVoiceSelection),
        },
        {
          label: t("planDisplay.rowProfanity"),
          values: ordered.map((p) => p.entitlements.allowProfanityFilter),
        },
        {
          label: t("planDisplay.rowVocab"),
          values: ordered.map((p) =>
            formatVocabEntitlement(
              p.entitlements.maxCustomVocabs,
              p.entitlements.maxTermsPerVocab,
              locale
            )
          ),
        },
      ],
    },
    {
      group: t("planDisplay.groupTranscripts"),
      rows: [
        {
          label: t("planDisplay.rowRetention"),
          values: ordered.map((p) =>
            t("planDisplay.retentionDays", { days: p.entitlements.transcriptRetentionDays })
          ),
        },
        {
          label: t("planDisplay.rowExportFormats"),
          values: ordered.map((p) => formatExportFormats(p.entitlements.exportFormats, locale)),
        },
        {
          label: t("planDisplay.rowListenerDownload"),
          values: ordered.map((p) => p.entitlements.allowListenerDownload),
        },
        {
          label: t("planDisplay.rowAiSummary"),
          values: ordered.map((p) => formatAiSummaryLevel(p.entitlements.aiSummaryLevel, locale)),
        },
        {
          label: t("planDisplay.rowAnalytics"),
          values: ordered.map((p) => formatAnalyticsLevel(p.entitlements.analyticsLevel, locale)),
        },
      ],
    },
    {
      group: t("planDisplay.groupBilling"),
      rows: [
        {
          label: t("planDisplay.rowAutoDegrade"),
          values: ordered.map((p) => p.entitlements.allowAutoDegradeTts),
        },
        {
          label: t("planDisplay.rowAutoTopup"),
          values: ordered.map((p) => p.entitlements.allowAutoTopup),
        },
        {
          label: t("planDisplay.rowVatInvoice"),
          values: ordered.map((p) => p.entitlements.allowVatInvoice),
        },
      ],
    },
  ];
}

/**
 * Badge colors for subscription and payment transaction statuses on the billing page.
 */
export function getStatusBadgeClass(status: string): string {
  if (status === SUBSCRIPTION_STATUS.PAST_DUE || status === "PENDING") {
    return "bg-amber-100 text-amber-800";
  }
  if (status === SUBSCRIPTION_STATUS.CANCELLED || status === "FAILED") {
    return "bg-destructive/10 text-destructive";
  }
  return "bg-emerald-50 text-emerald-700";
}

/** On-demand AI summary prices in Credits by plan entitlement level. */
export const AI_SUMMARY_PRICE_CREDITS: Record<"SOURCE_ONLY" | "MULTILINGUAL", number> = {
  SOURCE_ONLY: 15,
  MULTILINGUAL: 25,
};

/** Returns the AI summary Credit price for a plan level, or null when unavailable (`NONE`). */
export function aiSummaryPriceFor(level: AiSummaryLevel): number | null {
  if (level === AI_SUMMARY_LEVEL.NONE) {
    return null;
  }
  return AI_SUMMARY_PRICE_CREDITS[level];
}

/** Localized message for a failed plan change; delegates to the centralized error registry. */
export function planChangeErrorMessage(error: unknown, fallback: string): string {
  return apiErrorMessage(error, fallback);
}
