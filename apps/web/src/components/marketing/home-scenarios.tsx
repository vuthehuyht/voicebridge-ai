"use client";

import React, { useRef, useState, type KeyboardEvent } from "react";
import { AlertCircle, Handshake, Mic, Rocket, type LucideIcon } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages } from "@/lib/i18n/messages/home";
import {
  ConferenceIllustration,
  LaunchIllustration,
  PartnerIllustration,
} from "./scenario-illustrations";
import { SectionHeading } from "./section-heading";

type ScenarioId = "conference" | "partner" | "launch";

const SCENARIOS: ReadonlyArray<{
  id: ScenarioId;
  icon: LucideIcon;
  Illustration: () => React.JSX.Element;
}> = [
  { id: "conference", icon: Mic, Illustration: ConferenceIllustration },
  { id: "partner", icon: Handshake, Illustration: PartnerIllustration },
  { id: "launch", icon: Rocket, Illustration: LaunchIllustration },
];

const STEPS = [1, 2, 3, 4] as const;

function nextTabIndex(key: string, active: number): number | null {
  const last = SCENARIOS.length - 1;
  switch (key) {
    case "ArrowRight":
      return active === last ? 0 : active + 1;
    case "ArrowLeft":
      return active === 0 ? last : active - 1;
    case "Home":
      return 0;
    case "End":
      return last;
    default:
      return null;
  }
}

export function HomeScenarios() {
  const t = useDomainTranslator(homeMessages);
  const [active, setActive] = useState(0);
  const tabRefs = useRef<Array<HTMLButtonElement | null>>([]);

  // WAI-ARIA tabs pattern: arrows move selection and focus (wrapping), Home/End jump to the ends.
  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    const next = nextTabIndex(event.key, active);
    if (next === null) {
      return;
    }
    event.preventDefault();
    setActive(next);
    tabRefs.current[next]?.focus();
  };

  return (
    <section id="use" className="scroll-mt-20 py-20 sm:py-28">
      <div className="mx-auto max-w-7xl px-4 sm:px-6 lg:px-8">
        <SectionHeading
          eyebrow={t("scenarios.eyebrow")}
          title={t("scenarios.title")}
          lead={t("scenarios.lead")}
        />

        <div className="mt-9 flex justify-center">
          <div
            role="tablist"
            aria-label={t("scenarios.tablistAria")}
            className="flex max-w-full gap-1.5 overflow-x-auto rounded-2xl bg-slate-100 p-1.5"
          >
            {SCENARIOS.map((scenario, index) => {
              const selected = index === active;
              const Icon = scenario.icon;
              return (
                <button
                  key={scenario.id}
                  ref={(node) => {
                    tabRefs.current[index] = node;
                  }}
                  type="button"
                  role="tab"
                  id={`scenario-tab-${scenario.id}`}
                  aria-selected={selected}
                  aria-controls={`scenario-panel-${scenario.id}`}
                  tabIndex={selected ? 0 : -1}
                  onClick={() => setActive(index)}
                  onKeyDown={handleKeyDown}
                  className={
                    selected
                      ? "inline-flex shrink-0 items-center gap-2 rounded-xl bg-white px-4 py-3 text-sm font-semibold text-foreground shadow-sm sm:px-5 sm:text-[15px]"
                      : "inline-flex shrink-0 items-center gap-2 rounded-xl px-4 py-3 text-sm font-semibold text-slate-600 hover:text-foreground sm:px-5 sm:text-[15px]"
                  }
                >
                  <Icon className="h-4 w-4" />
                  {t(`scenarios.tab.${scenario.id}`)}
                </button>
              );
            })}
          </div>
        </div>

        {/* Every panel stays in the static HTML (crawlers see all three); inactive ones are hidden. */}
        {SCENARIOS.map(({ id, Illustration }, index) => (
          <div
            key={id}
            role="tabpanel"
            id={`scenario-panel-${id}`}
            aria-labelledby={`scenario-tab-${id}`}
            hidden={index !== active}
            tabIndex={0}
            // Tailwind's `grid` would override the [hidden] preflight rule, so toggle the class too.
            className={`${index === active ? "grid" : "hidden"} mt-8 grid-cols-1 overflow-hidden rounded-[28px] border border-border shadow-2xl shadow-slate-900/10 lg:grid-cols-2`}
          >
            <div className="p-6 sm:p-10 lg:p-12">
              <h3 className="text-2xl font-bold tracking-tight text-foreground">
                {t(`scenarios.${id}.title`)}
              </h3>
              <p className="mb-7 mt-4 flex gap-3 rounded-2xl border border-orange-200 bg-orange-50 px-4 py-3.5 text-[15px] leading-relaxed text-orange-800">
                <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
                <span>{t(`scenarios.${id}.pain`)}</span>
              </p>
              <ol className="flex flex-col gap-5">
                {STEPS.map((step) => (
                  <li key={step} className="flex gap-4">
                    <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-50 font-extrabold text-indigo-600">
                      {step}
                    </span>
                    <div>
                      <p className="font-semibold text-foreground">
                        {t(`scenarios.${id}.step${step}Title`)}
                      </p>
                      <p className="mt-0.5 text-[15px] leading-relaxed text-muted-foreground">
                        {t(`scenarios.${id}.step${step}Desc`)}
                      </p>
                    </div>
                  </li>
                ))}
              </ol>
            </div>
            <div className="flex min-h-[420px] items-center justify-center bg-gradient-to-br from-indigo-50 to-cyan-50 p-6 sm:p-10">
              <Illustration />
            </div>
          </div>
        ))}

        <p className="mt-6 text-center text-[15px] text-muted-foreground">{t("scenarios.also")}</p>
      </div>
    </section>
  );
}
