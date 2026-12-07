"use client";

import React, { useEffect, useState } from "react";
import { Headphones, Pause, Play } from "lucide-react";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { homeMessages, type HomeMessageKey } from "@/lib/i18n/messages/home";
import { LiveBadge } from "./live-badge";

export const DEMO_INTERVAL_MS = 3200;

const LINE_COUNT = 3;
const SUBTITLE_LANGS = ["vi", "ja", "ko"] as const;
type SubtitleLang = (typeof SUBTITLE_LANGS)[number];

// Fixed bar delays give the waveform an irregular, speech-like rhythm.
const WAVE_DELAYS = [0, 0.1, 0.25, 0.05, 0.3, 0.15, 0.4, 0.2, 0.35, 0.1, 0.45, 0.05, 0.3, 0.2];

// The host studio shows one room-wide listener total, so the demo does not split it by language.
export const DEMO_LISTENER_TOTAL = 287;

function lineKey(lang: "en" | SubtitleLang, index: number): HomeMessageKey {
  return `demo.line.${lang}.${index + 1}` as HomeMessageKey;
}

function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

/**
 * Scripted, client-only simulation of a live room: it never talks to the backend,
 * so the hero can show the product without a real session.
 */
export function HeroDemo() {
  const t = useDomainTranslator(homeMessages);
  const [index, setIndex] = useState(0);
  const [lang, setLang] = useState<SubtitleLang>("vi");
  // Everyone can pause the loop (WCAG 2.2.2). The static HTML always starts playing so
  // hydration matches; reduced-motion users are switched to paused right after mount.
  const [playing, setPlaying] = useState(true);

  useEffect(() => {
    if (prefersReducedMotion()) {
      setPlaying(false);
    }
  }, []);

  useEffect(() => {
    if (!playing) {
      return undefined;
    }
    const timer = window.setInterval(() => {
      setIndex((current) => (current + 1) % LINE_COUNT);
    }, DEMO_INTERVAL_MS);
    return () => window.clearInterval(timer);
  }, [playing]);

  return (
    <div className="relative mx-auto w-full max-w-xl xl:h-[540px]">
      {/* Speaker card */}
      <div
        aria-hidden="true"
        data-demo-overlay="true"
        className="pointer-events-none relative z-10 mb-4 rounded-2xl border border-border bg-card p-5 shadow-xl shadow-slate-900/10 xl:absolute xl:left-0 xl:top-8 xl:mb-0 xl:w-[330px]"
      >
        <div className="flex items-center gap-3">
          <span className="flex h-11 w-11 items-center justify-center rounded-full bg-gradient-to-br from-amber-400 to-orange-500 text-sm font-bold text-white">
            JL
          </span>
          <div>
            <p className="text-sm font-bold text-foreground">{t("demo.speakerName")}</p>
            <p className="text-xs text-muted-foreground">{t("demo.speakerRole")}</p>
          </div>
          <LiveBadge label={t("demo.liveBadge")} />
        </div>
        <div className="my-4 flex h-10 items-center gap-[3px]">
          {WAVE_DELAYS.map((delay, i) => (
            <span
              key={i}
              className="h-full flex-1 origin-center rounded-sm bg-gradient-to-b from-indigo-600 to-cyan-600 motion-safe:animate-pulse"
              style={{ animationDelay: `${delay}s`, transform: `scaleY(${0.3 + ((i * 37) % 70) / 100})` }}
            />
          ))}
        </div>
        <p className="text-[15px] leading-relaxed text-slate-700">{`"${t(lineKey("en", index))}"`}</p>
      </div>

      {/* Phone */}
      <div className="relative mx-auto h-[540px] w-[270px] rounded-[42px] bg-slate-900 p-3 shadow-2xl shadow-slate-900/40 xl:absolute xl:right-2 xl:top-0">
        <div className="flex h-full flex-col overflow-hidden rounded-[32px] bg-white">
          <div className="flex h-6 justify-center" aria-hidden="true">
            <span className="-mt-2 h-5 w-20 rounded-b-2xl bg-slate-900" />
          </div>
          <div className="border-b border-slate-100 px-4 pb-3 pt-1">
            <p className="text-[11px] text-muted-foreground">{t("demo.roomTitle")}</p>
            <p className="mt-0.5 text-sm font-bold text-foreground">{t("demo.panelTitle")}</p>
            <div role="group" aria-label={t("demo.chipsAria")} className="mt-2.5 flex gap-1.5">
              {SUBTITLE_LANGS.map((code) => (
                <button
                  key={code}
                  type="button"
                  aria-pressed={lang === code}
                  onClick={() => setLang(code)}
                  className={
                    lang === code
                      ? "rounded-full border border-indigo-600 bg-indigo-600 px-2.5 py-1 text-[11px] font-semibold text-white"
                      : "rounded-full border border-border px-2.5 py-1 text-[11px] font-semibold text-slate-600 hover:bg-muted"
                  }
                >
                  {t(`demo.chip.${code}`)}
                </button>
              ))}
            </div>
          </div>
          <ol className="flex flex-1 flex-col justify-end gap-2.5 px-4 py-3.5">
            {Array.from({ length: index + 1 }, (_, i) => (
              <li
                key={i}
                aria-current={i === index ? "true" : undefined}
                className={
                  i === index
                    ? "rounded-2xl border border-indigo-100 bg-indigo-50 px-3 py-2.5 text-[13px] leading-snug text-foreground"
                    : "rounded-2xl bg-slate-50 px-3 py-2.5 text-[13px] leading-snug text-slate-700"
                }
              >
                {t(lineKey(lang, i))}
              </li>
            ))}
          </ol>
          <div className="flex items-center justify-center gap-1.5 pb-1 text-[10px] text-slate-400">
            <span>{t("demo.caption")}</span>
            <button
              type="button"
              aria-label={playing ? t("demo.pause") : t("demo.play")}
              onClick={() => setPlaying((current) => !current)}
              className="rounded-full p-1 text-slate-500 hover:bg-muted hover:text-foreground"
            >
              {playing ? <Pause className="h-3 w-3" /> : <Play className="h-3 w-3" />}
            </button>
          </div>
          <div
            aria-hidden="true"
            className="flex items-center gap-2.5 border-t border-slate-100 px-4 pb-4 pt-3 text-xs text-slate-600"
          >
            <Headphones className="h-4 w-4 text-indigo-600" />
            <span>{t("demo.voiceToggle")}</span>
            <span className="relative ml-auto h-5 w-9 rounded-full bg-indigo-600">
              <span className="absolute right-0.5 top-0.5 h-4 w-4 rounded-full bg-white" />
            </span>
          </div>
        </div>
      </div>

      {/* Listener total */}
      <div
        aria-hidden="true"
        data-demo-overlay="true"
        className="pointer-events-none absolute bottom-8 left-10 z-20 hidden w-[220px] rounded-2xl border border-border bg-card px-4 py-3.5 text-[13px] shadow-xl shadow-slate-900/15 xl:block"
      >
        <p className="mb-1.5 font-bold text-foreground">{t("demo.watching")}</p>
        <p className="text-2xl font-extrabold text-foreground">
          {t("demo.listeners", { count: DEMO_LISTENER_TOTAL })}
        </p>
      </div>
    </div>
  );
}
