import { afterEach, describe, expect, it } from "vitest";
import { ApiError } from "./api-base";
import { resetLocaleStoreForTests, setCurrentLocale } from "./i18n/locale-store";
import { DEFAULT_FREE_ENTITLEMENTS, type CreditPackItem, type PlanItem } from "./plan-api";
import {
  aiSummaryPriceFor,
  buildComparisonGroupsFromPlans,
  getPlanBadgeStyle,
  getStatusBadgeClass,
  planChangeErrorMessage,
  sortCreditPacksByOrder,
  sortPlansByOrder,
  summarizePlanFeatures,
} from "./plan-display";

const FREE_PLAN: PlanItem = {
  code: "FREE",
  name: "Free",
  priceUsd: "0.00",
  monthlyCredits: "0.00",
  topupBonusPct: 0,
  entitlements: DEFAULT_FREE_ENTITLEMENTS,
  sortOrder: 1,
};

const BUSINESS_PLAN: PlanItem = {
  code: "BUSINESS",
  name: "Business",
  priceUsd: "59.00",
  monthlyCredits: "6000.00",
  topupBonusPct: 10,
  entitlements: {
    ...DEFAULT_FREE_ENTITLEMENTS,
    allowedRoomModes: ["1_ON_1", "BROADCAST"],
    maxTargetLangs: 6,
    maxListeners: 300,
    maxConcurrentRooms: 3,
    maxRoomDurationMinutes: null,
    allowRoomPasscode: true,
    allowScheduledRooms: true,
    maxSpeakersPerRoom: 3,
    brandingLevel: "CUSTOM_LOGO",
    allowTts: true,
    allowTtsVoiceSelection: true,
    allowProfanityFilter: true,
    transcriptRetentionDays: 90,
    exportFormats: ["txt", "md", "srt", "vtt", "csv"],
    allowListenerDownload: true,
    aiSummaryLevel: "MULTILINGUAL",
    analyticsLevel: "DETAILED_CSV",
    allowAutoDegradeTts: true,
    allowAutoTopup: true,
    allowVatInvoice: false,
  },
  sortOrder: 3,
};

describe("plan-display", () => {
  it("sorts plans and credit packs ascending by sortOrder without mutating input", () => {
    const unsortedPlans = [BUSINESS_PLAN, FREE_PLAN];
    const sortedPlans = sortPlansByOrder(unsortedPlans);
    expect(sortedPlans.map((p) => p.code)).toEqual(["FREE", "BUSINESS"]);
    expect(unsortedPlans[0].code).toBe("BUSINESS");

    const packs: CreditPackItem[] = [
      {
        code: "PACK_L",
        name: "Scale Pack",
        priceUsd: "100.00",
        baseCredits: "10000.00",
        bonusPct: 5,
        bonusCredits: "500.00",
        totalCredits: "10500.00",
        sortOrder: 3,
      },
      {
        code: "PACK_S",
        name: "Starter Pack",
        priceUsd: "10.00",
        baseCredits: "1000.00",
        bonusPct: 5,
        bonusCredits: "50.00",
        totalCredits: "1050.00",
        sortOrder: 1,
      },
    ];
    expect(sortCreditPacksByOrder(packs).map((p) => p.code)).toEqual(["PACK_S", "PACK_L"]);
  });

  it("summarizes allowAutoTopup and allowVatInvoice independently", () => {
    const autoTopupOnly = summarizePlanFeatures(BUSINESS_PLAN);
    expect(autoTopupOnly).toContain("Tự động nạp Credit (Auto Top-up)");
    expect(autoTopupOnly).not.toContain("Xuất hóa đơn VAT PDF");

    const vatOnlyPlan: PlanItem = {
      ...BUSINESS_PLAN,
      entitlements: {
        ...BUSINESS_PLAN.entitlements,
        allowAutoTopup: false,
        allowVatInvoice: true,
      },
    };
    const vatOnlyFeatures = summarizePlanFeatures(vatOnlyPlan);
    expect(vatOnlyFeatures).not.toContain("Tự động nạp Credit (Auto Top-up)");
    expect(vatOnlyFeatures).toContain("Xuất hóa đơn VAT PDF");
  });

  it("builds dynamic comparison groups matching ordered plan entitlements", () => {
    const groups = buildComparisonGroupsFromPlans([BUSINESS_PLAN, FREE_PLAN]);
    expect(groups).toHaveLength(4);
    const modeRow = groups[0].rows.find((row) => row.label === "Chế độ phòng");
    expect(modeRow?.values).toEqual(["1-on-1", "1-on-1 & Broadcast"]);
    const langRow = groups[0].rows.find((row) => row.label === "Ngôn ngữ đích đồng thời");
    expect(langRow?.values).toEqual(["1", "6"]);
    const vatRow = groups[3].rows.find((row) => row.label.includes("hóa đơn VAT"));
    expect(vatRow?.values).toEqual([false, false]);
    // Custom vocabularies were removed from every plan, so the matrix must not advertise them.
    const labels = groups.flatMap((group) => group.rows.map((row) => row.label));
    expect(labels.some((label) => /từ điển/i.test(label))).toBe(false);
  });

  it("maps each plan code to a distinct badge color and falls back to FREE styling for unknown codes", () => {
    expect(getPlanBadgeStyle("FREE").className).toContain("slate");
    expect(getPlanBadgeStyle("PRO").className).toContain("indigo");
    expect(getPlanBadgeStyle("BUSINESS").className).toContain("violet");
    expect(getPlanBadgeStyle("ENTERPRISE").className).toContain("amber");

    const codes = ["FREE", "PRO", "BUSINESS", "ENTERPRISE"] as const;
    const classNames = codes.map((code) => getPlanBadgeStyle(code).className);
    expect(new Set(classNames).size).toBe(4);

    expect(getPlanBadgeStyle("UNKNOWN").className).toBe(getPlanBadgeStyle("FREE").className);
    expect(getPlanBadgeStyle(null).label).toBe("Free");
    expect(getPlanBadgeStyle(undefined).label).toBe("Free");
  });
});

describe("getStatusBadgeClass", () => {
  it("maps warning, failure and success statuses to badge colors", () => {
    expect(getStatusBadgeClass("PAST_DUE")).toBe("bg-amber-100 text-amber-800");
    expect(getStatusBadgeClass("PENDING")).toBe("bg-amber-100 text-amber-800");
    expect(getStatusBadgeClass("CANCELLED")).toBe("bg-destructive/10 text-destructive");
    expect(getStatusBadgeClass("FAILED")).toBe("bg-destructive/10 text-destructive");
    expect(getStatusBadgeClass("ACTIVE")).toBe("bg-emerald-50 text-emerald-700");
  });
});

describe("planChangeErrorMessage", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("translates known plan change codes and falls back to caller fallback for unknown codes", () => {
    expect(
      planChangeErrorMessage(
        new ApiError(400, "PLAN_DOWNGRADE_NOT_AVAILABLE", "Only an active subscription..."),
        "fallback"
      )
    ).toBe("Không thể thay đổi lịch hạ gói với trạng thái gói hiện tại.");
    expect(
      planChangeErrorMessage(new ApiError(503, "STRIPE_UNAVAILABLE", "Stripe down"), "fallback")
    ).toBe("fallback");
    expect(planChangeErrorMessage(new Error("network"), "fallback")).toBe("fallback");
  });

  it("supports English localization for features, comparison matrix, and error messages", () => {
    const enFeatures = summarizePlanFeatures(BUSINESS_PLAN, "en");
    expect(enFeatures).toContain("1-on-1 & Broadcast · 6 languages · 300 listeners");
    expect(enFeatures).toContain("Auto Top-up Credits");

    const enGroups = buildComparisonGroupsFromPlans([BUSINESS_PLAN, FREE_PLAN], "en");
    const modeRow = enGroups[0].rows.find((row) => row.label === "Room modes");
    expect(modeRow?.values).toEqual(["1-on-1", "1-on-1 & Broadcast"]);

    setCurrentLocale("en");
    expect(
      planChangeErrorMessage(
        new ApiError(400, "PLAN_DOWNGRADE_NOT_AVAILABLE", "Only an active subscription..."),
        "fallback"
      )
    ).not.toBe("Không thể thay đổi lịch hạ gói với trạng thái gói hiện tại.");
  });
});

describe("aiSummaryPriceFor", () => {
  it("returns 15 for SOURCE_ONLY, 25 for MULTILINGUAL, and null for NONE", () => {
    expect(aiSummaryPriceFor("SOURCE_ONLY")).toBe(15);
    expect(aiSummaryPriceFor("MULTILINGUAL")).toBe(25);
    expect(aiSummaryPriceFor("NONE")).toBeNull();
  });
});
