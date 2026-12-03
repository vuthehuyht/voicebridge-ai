import { ApiError, apiErrorMessage } from "./api-base";
import {
  AI_SUMMARY_LEVEL,
  ANALYTICS_LEVEL,
  BRANDING_LEVEL,
  PLAN_CHANGE_ERROR_CODE,
  ROOM_MODE,
  SUBSCRIPTION_STATUS,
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

/** Builds Vietnamese feature bullet points directly from a plan's DB entitlements. */
export function summarizePlanFeatures(plan: PlanItem): string[] {
  const ent = plan.entitlements;
  const modes = ent.allowedRoomModes.includes(ROOM_MODE.BROADCAST)
    ? "1-on-1 & Broadcast"
    : "Chỉ 1-on-1";

  const features: string[] = [
    `${modes} · ${ent.maxTargetLangs} ngôn ngữ · ${ent.maxListeners.toLocaleString("vi-VN")} người nghe`,
    `${ent.maxConcurrentRooms} phòng song song${ent.maxRoomDurationMinutes ? ` (tối đa ${ent.maxRoomDurationMinutes}p)` : ""}`,
    ent.allowTts ? "Giọng đọc Neural TTS (Polly + Azure vi-VN)" : "Phụ đề realtime (Text-only)",
    `Lưu biên bản ${ent.transcriptRetentionDays} ngày${ent.exportFormats.length > 0 ? ` (${ent.exportFormats.map((f) => `.${f}`).join(", ")})` : ""}`,
  ];

  if (ent.aiSummaryLevel !== AI_SUMMARY_LEVEL.NONE) {
    features.push(
      ent.aiSummaryLevel === AI_SUMMARY_LEVEL.MULTILINGUAL
        ? "AI Summary đa ngôn ngữ (25 Cr)"
        : "AI Summary ngôn ngữ gốc (15 Cr)"
    );
  }
  if (ent.allowAutoTopup) {
    features.push("Tự động nạp Credit (Auto Top-up)");
  }
  if (ent.allowVatInvoice) {
    features.push("Xuất hóa đơn VAT PDF");
  }

  return features;
}

function formatBrandingLevel(level: PlanItem["entitlements"]["brandingLevel"]): ComparisonCellValue {
  if (level === BRANDING_LEVEL.WHITE_LABEL) {
    return "Full White-label";
  }
  if (level === BRANDING_LEVEL.CUSTOM_LOGO) {
    return "Custom Logo/Màu";
  }
  return false;
}

function formatVocabEntitlement(maxVocabs: number, maxTerms: number): string {
  if (maxVocabs <= 0) {
    return "0";
  }
  if (maxVocabs >= 100) {
    return "Không giới hạn + CSV";
  }
  return `${maxVocabs} bộ (${maxTerms} từ)`;
}

function formatExportFormats(formats: string[]): string {
  if (formats.length === 0) {
    return "Chỉ xem online";
  }
  return formats.map((fmt) => `.${fmt}`).join(", ");
}

function formatAiSummaryLevel(level: PlanItem["entitlements"]["aiSummaryLevel"]): ComparisonCellValue {
  if (level === AI_SUMMARY_LEVEL.MULTILINGUAL) {
    return "Đa ngôn ngữ (25 Cr)";
  }
  if (level === AI_SUMMARY_LEVEL.SOURCE_ONLY) {
    return "Ngôn ngữ gốc (15 Cr)";
  }
  return false;
}

function formatAnalyticsLevel(level: PlanItem["entitlements"]["analyticsLevel"]): string {
  if (level === ANALYTICS_LEVEL.DETAILED_PDF) {
    return "Chi tiết + PDF";
  }
  if (level === ANALYTICS_LEVEL.DETAILED_CSV) {
    return "Chi tiết + CSV";
  }
  return "Cơ bản";
}

/** Builds the public pricing comparison matrix dynamically from API plans. */
export function buildComparisonGroupsFromPlans(plans: PlanItem[]): PlanComparisonGroup[] {
  const ordered = sortPlansByOrder(plans);
  return [
    {
      group: "Phòng & điều khiển",
      rows: [
        {
          label: "Chế độ phòng",
          values: ordered.map((p) =>
            p.entitlements.allowedRoomModes.includes(ROOM_MODE.BROADCAST)
              ? "1-on-1 & Broadcast"
              : "1-on-1"
          ),
        },
        {
          label: "Ngôn ngữ đích đồng thời",
          values: ordered.map((p) => String(p.entitlements.maxTargetLangs)),
        },
        {
          label: "Sĩ số người nghe tối đa",
          values: ordered.map((p) => p.entitlements.maxListeners.toLocaleString("vi-VN")),
        },
        {
          label: "Số phòng chạy song song",
          values: ordered.map((p) =>
            p.entitlements.maxRoomDurationMinutes
              ? `${p.entitlements.maxConcurrentRooms} (tối đa ${p.entitlements.maxRoomDurationMinutes}p)`
              : String(p.entitlements.maxConcurrentRooms)
          ),
        },
        {
          label: "Mật khẩu phòng & lên lịch trước",
          values: ordered.map(
            (p) => p.entitlements.allowRoomPasscode && p.entitlements.allowScheduledRooms
          ),
        },
        {
          label: "Nhiều diễn giả luân phiên (Co-Host)",
          values: ordered.map((p) => String(p.entitlements.maxSpeakersPerRoom)),
        },
        {
          label: "Tùy biến thương hiệu phòng nghe",
          values: ordered.map((p) => formatBrandingLevel(p.entitlements.brandingLevel)),
        },
      ],
    },
    {
      group: "AI & giọng đọc",
      rows: [
        {
          label: "Giọng đọc Neural TTS (Polly + Azure vi-VN)",
          values: ordered.map((p) => p.entitlements.allowTts),
        },
        {
          label: "Chọn giọng đọc Nam / Nữ theo ngôn ngữ",
          values: ordered.map((p) => p.entitlements.allowTtsVoiceSelection),
        },
        {
          label: "Lọc từ nhạy cảm (Profanity Masking)",
          values: ordered.map((p) => p.entitlements.allowProfanityFilter),
        },
        {
          label: "Bộ từ điển chuyên ngành",
          values: ordered.map((p) =>
            formatVocabEntitlement(
              p.entitlements.maxCustomVocabs,
              p.entitlements.maxTermsPerVocab
            )
          ),
        },
      ],
    },
    {
      group: "Biên bản & hậu kỳ",
      rows: [
        {
          label: "Thời gian lưu trữ biên bản trên S3",
          values: ordered.map((p) => `${p.entitlements.transcriptRetentionDays} ngày`),
        },
        {
          label: "Định dạng xuất file biên bản",
          values: ordered.map((p) => formatExportFormats(p.entitlements.exportFormats)),
        },
        {
          label: "Cho phép người nghe tải biên bản",
          values: ordered.map((p) => p.entitlements.allowListenerDownload),
        },
        {
          label: "AI tóm tắt cuộc họp (Bedrock)",
          values: ordered.map((p) => formatAiSummaryLevel(p.entitlements.aiSummaryLevel)),
        },
        {
          label: "Thống kê phân tích phiên (Analytics)",
          values: ordered.map((p) => formatAnalyticsLevel(p.entitlements.analyticsLevel)),
        },
      ],
    },
    {
      group: "Thanh toán & hỗ trợ",
      rows: [
        {
          label: "Hạ cấp mềm tắt TTS khi còn < 1 phút",
          values: ordered.map((p) => p.entitlements.allowAutoDegradeTts),
        },
        {
          label: "Tự động nạp gói Credit (Auto Top-up)",
          values: ordered.map((p) => p.entitlements.allowAutoTopup),
        },
        {
          label: "Xuất hóa đơn VAT doanh nghiệp (PDF)",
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

const PLAN_CHANGE_ERROR_MESSAGE: Record<string, string> = {
  [PLAN_CHANGE_ERROR_CODE.PLAN_DOWNGRADE_REQUIRES_SCHEDULE]:
    "Gói thấp hơn chỉ áp dụng từ kỳ gia hạn tiếp theo. Vui lòng dùng nút Hạ gói để lên lịch.",
  [PLAN_CHANGE_ERROR_CODE.PLAN_DOWNGRADE_NOT_AVAILABLE]:
    "Không thể thay đổi lịch hạ gói với trạng thái gói hiện tại.",
  [PLAN_CHANGE_ERROR_CODE.PLAN_STRIPE_PRICE_NOT_CONFIGURED]:
    "Gói này tạm thời chưa hỗ trợ hạ gói. Vui lòng liên hệ hỗ trợ.",
};

/** Vietnamese message for a failed plan change; the plan routes answer in English. */
export function planChangeErrorMessage(error: unknown, fallback: string): string {
  if (error instanceof ApiError && error.code && PLAN_CHANGE_ERROR_MESSAGE[error.code]) {
    return PLAN_CHANGE_ERROR_MESSAGE[error.code];
  }
  return apiErrorMessage(error, fallback);
}
