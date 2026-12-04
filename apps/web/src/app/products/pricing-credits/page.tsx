"use client";

import React, { useEffect, useState } from "react";
import { Check, ChevronDown, Coins, HelpCircle, Minus, Sparkles } from "lucide-react";
import { ProductPageShell } from "@/components/products/product-page-shell";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { marketingMessages } from "@/lib/i18n/messages/marketing";
import {
  CREDIT_PACK_CODE,
  PLAN_CODE,
  type PlanItem,
  listPlans,
} from "@/lib/plan-api";
import {
  type ComparisonCellValue,
  type PlanComparisonGroup,
  buildComparisonGroupsFromPlans,
  sortPlansByOrder,
  summarizePlanFeatures,
} from "@/lib/plan-display";
import { cn, formatCredits, parseDecimalNumber } from "@/lib/utils";

const TOPUP_PACKS = [
  { code: CREDIT_PACK_CODE.PACK_S, name: "Starter Pack", price: "$10", credits: "1.000 Cr" },
  { code: CREDIT_PACK_CODE.PACK_M, name: "Growth Pack", price: "$30", credits: "3.000 Cr" },
  { code: CREDIT_PACK_CODE.PACK_L, name: "Scale Pack", price: "$100", credits: "10.000 Cr" },
];

export default function PricingCreditsProductPage() {
  const { locale } = useI18n();
  const t = useDomainTranslator(marketingMessages);
  const [targetLangs, setTargetLangs] = useState(3);
  const [listeners, setListeners] = useState(50);
  const [withTts, setWithTts] = useState(true);
  const [openFaqIndex, setOpenFaqIndex] = useState<number | null>(0);
  const [apiPlans, setApiPlans] = useState<PlanItem[] | null>(null);

  useEffect(() => {
    let cancelled = false;
    void listPlans()
      .then((resp) => {
        if (!cancelled && resp.plans.length > 0) {
          setApiPlans(sortPlansByOrder(resp.plans));
        }
      })
      .catch(() => {
        // Gracefully retain static fallback catalog when API is offline.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const staticPlans = [
    {
      code: PLAN_CODE.FREE,
      name: "Free",
      priceNum: 0,
      price: "$0",
      credits: t("pricing.creditsTrial"),
      bonus: "+0% Top-up",
      highlight: false,
      features: [
        t("pricing.plan.free.feat1"),
        t("pricing.plan.free.feat2"),
        t("pricing.plan.free.feat3"),
        t("pricing.plan.free.feat4"),
      ],
    },
    {
      code: PLAN_CODE.PRO,
      name: "Pro",
      priceNum: 19,
      price: t("pricing.priceMonthly", { price: 19 }),
      credits: t("pricing.creditsMonthly", { credits: formatCredits(1800) }),
      bonus: "+5% Top-up",
      highlight: true,
      features: [
        t("pricing.plan.pro.feat1"),
        t("pricing.plan.pro.feat2"),
        t("pricing.plan.pro.feat3"),
        t("pricing.plan.pro.feat4"),
      ],
    },
    {
      code: PLAN_CODE.BUSINESS,
      name: "Business",
      priceNum: 59,
      price: t("pricing.priceMonthly", { price: 59 }),
      credits: t("pricing.creditsMonthly", { credits: formatCredits(6000) }),
      bonus: "+10% Top-up",
      highlight: false,
      features: [
        t("pricing.plan.business.feat1"),
        t("pricing.plan.business.feat2"),
        t("pricing.plan.business.feat3"),
        t("pricing.plan.business.feat4"),
      ],
    },
    {
      code: PLAN_CODE.ENTERPRISE,
      name: "Enterprise",
      priceNum: 199,
      price: t("pricing.priceMonthly", { price: 199 }),
      credits: t("pricing.creditsMonthly", { credits: formatCredits(21000) }),
      bonus: "+15% Top-up",
      highlight: false,
      features: [
        t("pricing.plan.enterprise.feat1"),
        t("pricing.plan.enterprise.feat2"),
        t("pricing.plan.enterprise.feat3"),
        t("pricing.plan.enterprise.feat4"),
      ],
    },
  ];

  const staticComparisonGroups: PlanComparisonGroup[] = [
    {
      group: t("pricing.matrix.group.rooms"),
      rows: [
        {
          label: t("pricing.matrix.row.roomMode"),
          values: [
            "1-on-1",
            t("pricing.matrix.val.modeBroadcast"),
            t("pricing.matrix.val.modeBroadcast"),
            t("pricing.matrix.val.modeBroadcast"),
          ],
        },
        { label: t("pricing.matrix.row.targetLangs"), values: ["1", "3", "6", "10"] },
        { label: t("pricing.matrix.row.maxListeners"), values: ["2", "100", "300", "1.000"] },
        {
          label: t("pricing.matrix.row.concurrentRooms"),
          values: [t("pricing.matrix.val.freeConcurrent"), "1", "3", "10"],
        },
        { label: t("pricing.matrix.row.passcodeSchedule"), values: [false, true, true, true] },
        { label: t("pricing.matrix.row.coHosts"), values: ["1", "1", "3", "10"] },
        {
          label: t("pricing.matrix.row.branding"),
          values: [false, false, t("pricing.matrix.val.customBranding"), "Full White-label"],
        },
      ],
    },
    {
      group: t("pricing.matrix.group.ai"),
      rows: [
        { label: t("pricing.matrix.row.neuralTts"), values: [false, true, true, true] },
        { label: t("pricing.matrix.row.voiceGender"), values: [false, false, true, true] },
        { label: t("pricing.matrix.row.profanity"), values: [false, true, true, true] },
        {
          label: t("pricing.matrix.row.vocabularies"),
          values: [
            "0",
            t("pricing.matrix.val.vocabPro"),
            t("pricing.matrix.val.vocabBusiness"),
            t("pricing.matrix.val.vocabEnterprise"),
          ],
        },
      ],
    },
    {
      group: t("pricing.matrix.group.transcripts"),
      rows: [
        {
          label: t("pricing.matrix.row.retention"),
          values: [
            t("pricing.matrix.val.days", { count: 7 }),
            t("pricing.matrix.val.days", { count: 30 }),
            t("pricing.matrix.val.days", { count: 90 }),
            t("pricing.matrix.val.days", { count: 365 }),
          ],
        },
        {
          label: t("pricing.matrix.row.exportFormats"),
          values: [
            t("pricing.matrix.val.onlineOnly"),
            ".txt, .md",
            ".txt, .md, .srt, .vtt, .csv",
            t("pricing.matrix.val.fullFormats"),
          ],
        },
        { label: t("pricing.matrix.row.listenerDownload"), values: [false, false, true, true] },
        {
          label: t("pricing.matrix.row.aiSummary"),
          values: [
            false,
            t("pricing.matrix.val.summarySource"),
            t("pricing.matrix.val.summaryMulti"),
            t("pricing.matrix.val.summaryMulti"),
          ],
        },
        {
          label: t("pricing.matrix.row.analytics"),
          values: [
            t("pricing.matrix.val.analyticsBasic"),
            t("pricing.matrix.val.analyticsBasic"),
            t("pricing.matrix.val.analyticsCsv"),
            t("pricing.matrix.val.analyticsPdf"),
          ],
        },
      ],
    },
    {
      group: t("pricing.matrix.group.billing"),
      rows: [
        { label: t("pricing.matrix.row.softDegrade"), values: [false, true, true, true] },
        { label: t("pricing.matrix.row.autoTopup"), values: [false, false, true, true] },
        { label: t("pricing.matrix.row.vatInvoice"), values: [false, false, true, true] },
      ],
    },
  ];

  const faqs = [
    { q: t("pricing.faq.q1"), a: t("pricing.faq.a1") },
    { q: t("pricing.faq.q2"), a: t("pricing.faq.a2") },
    { q: t("pricing.faq.q3"), a: t("pricing.faq.a3") },
    { q: t("pricing.faq.q4"), a: t("pricing.faq.a4") },
  ];

  const renderMatrixCell = (val: ComparisonCellValue) => {
    if (typeof val === "boolean") {
      return val ? (
        <Check
          className="mx-auto h-4 w-4 text-emerald-600"
          aria-label={t("pricing.matrix.supportedAria")}
        />
      ) : (
        <Minus
          className="mx-auto h-4 w-4 text-slate-300"
          aria-label={t("pricing.matrix.unsupportedAria")}
        />
      );
    }
    return <span className="text-xs font-medium text-foreground">{val}</span>;
  };

  const displayedPlans = apiPlans
    ? apiPlans.map((plan) => {
        const priceNum = parseDecimalNumber(plan.priceUsd);
        const monthlyCreditsNum = parseDecimalNumber(plan.monthlyCredits);
        return {
          code: plan.code,
          name: plan.name,
          priceNum,
          price:
            priceNum > 0 ? t("pricing.priceMonthly", { price: priceNum }) : "$0",
          credits:
            monthlyCreditsNum > 0
              ? t("pricing.creditsMonthly", {
                  credits: formatCredits(monthlyCreditsNum),
                })
              : t("pricing.creditsTrial"),
          bonus: `+${plan.topupBonusPct}% Top-up`,
          highlight: plan.code === PLAN_CODE.PRO,
          features: summarizePlanFeatures(plan, locale),
        };
      })
    : staticPlans;

  const comparisonGroups = apiPlans
    ? buildComparisonGroupsFromPlans(apiPlans, locale)
    : staticComparisonGroups;

  // Per-minute estimate based on retail rates (STT 5.5 + MT ~2.8/lang + TTS ~3.2/lang + Listeners 0.5/100)
  const sttPerMin = 5.5;
  const mtPerMin = targetLangs * 2.8;
  const ttsPerMin = withTts ? targetLangs * 3.2 : 0;
  const listenerPerMin = (listeners / 100) * 0.5;
  const burnRatePerMin = sttPerMin + mtPerMin + ttsPerMin + listenerPerMin;
  const proApiPlan = apiPlans?.find((p) => p.code === PLAN_CODE.PRO);
  const proPlanMonthly = parseDecimalNumber(proApiPlan?.monthlyCredits, 1800);
  const proMinutes = Math.floor(proPlanMonthly / burnRatePerMin);

  return (
    <ProductPageShell
      badge={t("pricing.badge")}
      title={t("pricing.title")}
      subtitle={t("pricing.subtitle")}
    >
      <div className="grid grid-cols-1 gap-4 md:grid-cols-2 lg:grid-cols-4">
        {displayedPlans.map((plan) => (
          <div
            key={plan.code}
            className={cn(
              "flex flex-col justify-between rounded-2xl border bg-card p-5 shadow-sm",
              plan.highlight
                ? "border-indigo-600 ring-1 ring-indigo-600/20"
                : "border-border"
            )}
          >
            <div>
              <div className="flex items-center justify-between">
                <span className="text-sm font-bold text-foreground">{plan.name}</span>
                {plan.highlight && (
                  <span className="rounded-full bg-indigo-50 px-2 py-0.5 text-[10px] font-bold text-indigo-700">
                    {t("pricing.popular")}
                  </span>
                )}
              </div>
              <p className="mt-2 text-2xl font-bold text-foreground">{plan.price}</p>
              <p className="mt-1 text-xs font-semibold text-indigo-600">{plan.credits}</p>
              <p className="text-[11px] text-muted-foreground">
                {t("pricing.bonusPrefix", { bonus: plan.bonus })}
              </p>
              <ul className="mt-4 space-y-2 text-xs text-muted-foreground">
                {plan.features.map((feat) => (
                  <li key={feat} className="flex items-start gap-2">
                    <Check className="mt-0.5 h-3.5 w-3.5 shrink-0 text-emerald-600" />
                    <span>{feat}</span>
                  </li>
                ))}
              </ul>
            </div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-12">
        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm lg:col-span-7">
          <div className="flex items-center gap-2">
            <Coins className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-bold text-foreground">
              {t("pricing.sim.title")}
            </h2>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {t("pricing.sim.subtitle")}
          </p>

          <div className="mt-5 space-y-4">
            <div>
              <div className="flex justify-between text-xs font-medium">
                <span>{t("pricing.sim.targetLangsLabel")}</span>
                <span className="font-bold text-indigo-600">
                  {t("pricing.sim.targetLangsValue", { count: targetLangs })}
                </span>
              </div>
              <input
                type="range"
                min={1}
                max={10}
                value={targetLangs}
                onChange={(e) => setTargetLangs(Number(e.target.value))}
                className="mt-2 w-full accent-indigo-600"
              />
            </div>

            <div>
              <div className="flex justify-between text-xs font-medium">
                <span>{t("pricing.sim.listenersLabel")}</span>
                <span className="font-bold text-indigo-600">
                  {t("pricing.sim.listenersValue", { count: listeners })}
                </span>
              </div>
              <input
                type="range"
                min={10}
                max={1000}
                step={10}
                value={listeners}
                onChange={(e) => setListeners(Number(e.target.value))}
                className="mt-2 w-full accent-indigo-600"
              />
            </div>

            <label className="flex cursor-pointer items-center gap-2.5 text-xs font-medium text-foreground">
              <input
                type="checkbox"
                checked={withTts}
                onChange={(e) => setWithTts(e.target.checked)}
                className="h-4 w-4 rounded border-border accent-indigo-600"
              />
              <span>{t("pricing.sim.ttsLabel")}</span>
            </label>
          </div>

          <div className="mt-6 grid grid-cols-2 gap-3 rounded-xl bg-slate-50 p-4">
            <div>
              <p className="text-[11px] text-muted-foreground">
                {t("pricing.sim.burnRateLabel")}
              </p>
              <p className="text-xl font-bold text-indigo-700">
                {t("pricing.sim.burnRateValue", { rate: burnRatePerMin.toFixed(1) })}
              </p>
            </div>
            <div>
              <p className="text-[11px] text-muted-foreground">
                {t("pricing.sim.durationLabel", {
                  name: proApiPlan?.name ?? PLAN_CODE.PRO,
                  credits: formatCredits(proPlanMonthly),
                })}
              </p>
              <p className="text-xl font-bold text-emerald-700">
                {t("pricing.sim.durationValue", { minutes: proMinutes })}
              </p>
            </div>
          </div>
        </div>

        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm lg:col-span-5">
          <div className="flex items-center gap-2">
            <Sparkles className="h-4 w-4 text-indigo-600" />
            <h2 className="text-base font-bold text-foreground">
              {t("pricing.topup.title")}
            </h2>
          </div>
          <p className="mt-1 text-xs text-muted-foreground">
            {t("pricing.topup.subtitle")}
          </p>
          <div className="mt-4 space-y-3">
            {TOPUP_PACKS.map((pack) => (
              <div
                key={pack.code}
                className="flex items-center justify-between rounded-xl border border-border bg-background px-4 py-3"
              >
                <div>
                  <p className="text-xs font-bold text-foreground">{pack.name}</p>
                  <p className="text-[11px] text-muted-foreground">
                    {t("pricing.topup.baseCredits", { credits: pack.credits })}
                  </p>
                </div>
                <span className="rounded-lg bg-indigo-50 px-3 py-1 text-xs font-bold text-indigo-700">
                  {pack.price}
                </span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Feature Comparison Matrix */}
      <div className="overflow-hidden rounded-2xl border border-border bg-card shadow-sm">
        <div className="border-b border-border px-6 py-5">
          <h2 className="text-base font-bold text-foreground">
            {t("pricing.matrix.title", { count: displayedPlans.length })}
          </h2>
          <p className="mt-1 text-xs text-muted-foreground">
            {t("pricing.matrix.subtitle")}
          </p>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full min-w-[680px] border-collapse text-left">
            <thead>
              <tr className="border-b border-border bg-slate-50/80 text-xs font-bold text-foreground">
                <th className="px-6 py-3.5">{t("pricing.matrix.featureHeader")}</th>
                {displayedPlans.map((plan) => (
                  <th
                    key={plan.code}
                    className={cn(
                      "px-4 py-3.5 text-center",
                      plan.highlight && "text-indigo-700"
                    )}
                  >
                    {plan.name} (${plan.priceNum})
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {comparisonGroups.map((section) => (
                <React.Fragment key={section.group}>
                  <tr className="border-b border-border bg-muted/40">
                    <td
                      colSpan={displayedPlans.length + 1}
                      className="px-6 py-2.5 text-[11px] font-bold uppercase tracking-wider text-muted-foreground"
                    >
                      {section.group}
                    </td>
                  </tr>
                  {section.rows.map((row) => (
                    <tr
                      key={row.label}
                      className="border-b border-border/60 last:border-b-0"
                    >
                      <td className="px-6 py-3 text-xs font-medium text-foreground">
                        {row.label}
                      </td>
                      {row.values.map((val, idx) => (
                        <td
                          key={`${row.label}-${idx}`}
                          className={cn(
                            "px-4 py-3 text-center",
                            displayedPlans[idx]?.highlight && "bg-indigo-50/30"
                          )}
                        >
                          {renderMatrixCell(val)}
                        </td>
                      ))}
                    </tr>
                  ))}
                </React.Fragment>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      {/* FAQ Accordion */}
      <div className="rounded-2xl border border-border bg-card p-6 shadow-sm">
        <div className="flex items-center gap-2">
          <HelpCircle className="h-4 w-4 text-indigo-600" />
          <h2 className="text-base font-bold text-foreground">
            {t("pricing.faq.title")}
          </h2>
        </div>

        <div className="mt-4 divide-y divide-border/70">
          {faqs.map((item, index) => {
            const isOpen = openFaqIndex === index;
            return (
              <div key={item.q} className="py-3.5 first:pt-1 last:pb-0">
                <button
                  type="button"
                  aria-expanded={isOpen}
                  onClick={() => setOpenFaqIndex(isOpen ? null : index)}
                  className="flex w-full items-center justify-between gap-4 text-left text-xs font-semibold text-foreground hover:text-indigo-700 sm:text-sm"
                >
                  <span>{item.q}</span>
                  <ChevronDown
                    className={cn(
                      "h-4 w-4 shrink-0 text-muted-foreground transition-transform duration-150",
                      isOpen && "rotate-180 text-indigo-600"
                    )}
                  />
                </button>
                {isOpen && (
                  <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
                    {item.a}
                  </p>
                )}
              </div>
            );
          })}
        </div>
      </div>
    </ProductPageShell>
  );
}
