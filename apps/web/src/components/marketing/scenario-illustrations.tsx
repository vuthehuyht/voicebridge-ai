"use client";

import React from "react";
import { Headphones, Link2, Smartphone } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages } from "@/lib/i18n/messages/home";
import { LiveBadge } from "./live-badge";

// A fixed 7x7 pattern that reads as a QR code at a glance; it encodes nothing.
const QR_PATTERN = "1111111100100110110110100111010011001101101000011";

const SEATS: ReadonlyArray<{ lang: string; voice: boolean }> = [
  { lang: "VI", voice: false },
  { lang: "JA", voice: false },
  { lang: "KO", voice: true },
  { lang: "VI", voice: false },
  { lang: "ZH", voice: false },
  { lang: "TH", voice: true },
  { lang: "JA", voice: false },
  { lang: "VI", voice: false },
  { lang: "KO", voice: false },
  { lang: "VI", voice: true },
  { lang: "TH", voice: false },
  { lang: "ZH", voice: false },
];

// Mirrors the host studio's room-wide "active / max listeners" readout (no per-language split).
export const LAUNCH_LISTENERS = { active: 522, max: 1000 } as const;

// One-way today: the host speaks, the partner reads the translation.
const PARTNER_MESSAGES = [1, 2, 3] as const;

export function ConferenceIllustration() {
  const t = useDomainTranslator(homeMessages);
  return (
    <div aria-hidden="true" className="w-full max-w-md">
      <div className="flex items-center gap-4 rounded-2xl bg-slate-900 p-4 text-white shadow-xl shadow-slate-900/30">
        <div className="grid h-20 w-20 shrink-0 grid-cols-7 gap-0.5 rounded-lg bg-white p-1.5">
          {Array.from(QR_PATTERN, (bit, i) => (
            <span key={i} className={bit === "1" ? "rounded-[1px] bg-slate-900" : ""} />
          ))}
        </div>
        <div>
          <p className="text-base font-bold">{t("scenarios.conference.qrTitle")}</p>
          <p className="mt-1 text-xs text-slate-400">{t("scenarios.conference.qrEvent")}</p>
          <p className="text-xs text-slate-400">EN → VI · JA · KO · ZH · TH</p>
        </div>
      </div>
      <div className="mt-7 grid grid-cols-6 gap-3">
        {SEATS.map((seat, i) => (
          <div
            key={i}
            className="flex flex-col items-center gap-1 rounded-xl bg-white py-2 text-[11px] font-bold text-indigo-600 shadow-md shadow-slate-900/10"
          >
            {seat.voice ? <Headphones className="h-4 w-4" /> : <Smartphone className="h-4 w-4" />}
            {seat.lang}
          </div>
        ))}
      </div>
    </div>
  );
}

export function PartnerIllustration() {
  const t = useDomainTranslator(homeMessages);
  return (
    <div aria-hidden="true" className="flex w-full max-w-md flex-col gap-3.5">
      {PARTNER_MESSAGES.map((n) => (
        <div key={n} className="max-w-[90%] rounded-2xl bg-white px-4 py-3 text-sm shadow-lg shadow-slate-900/10">
          <p className="mb-1 text-[11px] font-bold opacity-60">
            {t(`scenarios.partner.msg${n}Speaker`)}
          </p>
          <p>{t(`scenarios.partner.msg${n}Text`)}</p>
          <p className="mt-1.5 border-t border-dashed border-indigo-200 pt-1.5 text-[13px] text-indigo-700">
            {t(`scenarios.partner.msg${n}Translation`)}
          </p>
        </div>
      ))}
    </div>
  );
}

export function LaunchIllustration() {
  const t = useDomainTranslator(homeMessages);
  return (
    <div aria-hidden="true" className="w-full max-w-md">
      <div className="rounded-2xl bg-white p-5 shadow-xl shadow-slate-900/15">
        <div className="flex items-center">
          <p className="text-[15px] font-bold text-foreground">{t("scenarios.launch.eventTitle")}</p>
          <LiveBadge label={t("scenarios.launch.liveBadge")} />
        </div>
        <p className="mt-4 text-[13px] font-semibold text-muted-foreground">
          <span className="text-3xl font-extrabold text-foreground">{LAUNCH_LISTENERS.active}</span>
          {` / ${LAUNCH_LISTENERS.max} · ${t("scenarios.launch.listening")}`}
        </p>
        <span className="mt-3 block h-2.5 overflow-hidden rounded-full bg-slate-100">
          <span
            className="block h-full rounded-full bg-gradient-to-r from-indigo-600 to-cyan-600"
            style={{ width: `${Math.round((LAUNCH_LISTENERS.active / LAUNCH_LISTENERS.max) * 100)}%` }}
          />
        </span>
      </div>
      <div className="mt-4 flex items-center gap-3 rounded-2xl bg-white px-4 py-3.5 text-sm shadow-xl shadow-slate-900/15">
        <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-50 text-emerald-600">
          <Link2 className="h-5 w-5" />
        </span>
        <div>
          <p className="font-bold text-foreground">{t("scenarios.launch.shareTitle")}</p>
          <p className="text-[13px] text-muted-foreground">{t("scenarios.launch.shareDesc")}</p>
        </div>
      </div>
    </div>
  );
}
