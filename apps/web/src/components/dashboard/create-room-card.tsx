"use client";

import React, { useEffect, useState } from "react";
import { Check, Lock, Play } from "lucide-react";
import { dashboardMessages } from "@/lib/i18n/messages/dashboard";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import {
  DEFAULT_FREE_ENTITLEMENTS,
  PLAN_CODE,
  ROOM_MODE,
  type PlanEntitlements,
  type RoomModeEntitlement,
} from "@/lib/plan-api";
import { cn } from "@/lib/utils";

export type RoomMode = RoomModeEntitlement;

export interface CreateRoomFormPayload {
  title: string;
  mode: RoomMode;
  sourceLang: string;
  targetLangs: string[];
  passcode?: string | null;
  allowTranscriptDownload: boolean;
}

interface CreateRoomCardProps {
  initialSourceLang?: string | null;
  initialTargetLangs?: string[];
  planCode?: string;
  entitlements?: PlanEntitlements | null;
  onCreateRoom: (payload: CreateRoomFormPayload) => void;
}

const SOURCE_LANGUAGES = [
  { code: "vi-VN", labelKey: "createRoom.langViLabel" as const },
  { code: "en-US", label: "English - US (en-US)" },
  { code: "ja-JP", label: "日本語 - Japanese (ja-JP)" },
  { code: "ko-KR", label: "한국어 - Korean (ko-KR)" },
  { code: "zh-CN", label: "中文 - Chinese (zh-CN)" },
];

const TARGET_LANGUAGES = [
  { code: "vi-VN", labelKey: "createRoom.langViShort" as const },
  { code: "en-US", label: "English (US)" },
  { code: "ja-JP", label: "Japanese" },
  { code: "ko-KR", label: "Korean" },
  { code: "zh-CN", label: "Chinese" },
  { code: "fr-FR", label: "French" },
  { code: "de-DE", label: "German" },
  { code: "es-ES", label: "Spanish" },
  { code: "th-TH", label: "Thai" },
  { code: "id-ID", label: "Indonesian" },
  { code: "pt-BR", label: "Portuguese" },
  { code: "ru-RU", label: "Russian" },
  { code: "ar-SA", label: "Arabic" },
];

export function CreateRoomCard({
  initialSourceLang,
  initialTargetLangs,
  planCode,
  entitlements,
  onCreateRoom,
}: CreateRoomCardProps) {
  const { locale } = useI18n();
  const t = useDomainTranslator(dashboardMessages);
  // Fail-closed to FREE entitlements until GET /api/v1/users/me confirms a higher tier.
  const effectiveEntitlements = entitlements ?? DEFAULT_FREE_ENTITLEMENTS;
  const allowBroadcast = effectiveEntitlements.allowedRoomModes.includes(ROOM_MODE.BROADCAST);
  const maxTargetLanguages = effectiveEntitlements.maxTargetLangs;
  const allowListenerDownload = effectiveEntitlements.allowListenerDownload;
  const allowRoomPasscode = effectiveEntitlements.allowRoomPasscode;
  const maxListeners = effectiveEntitlements.maxListeners;
  const maxDurationMinutes = effectiveEntitlements.maxRoomDurationMinutes;

  const [title, setTitle] = useState("");
  const [passcode, setPasscode] = useState("");
  const [mode, setMode] = useState<RoomMode>(
    allowBroadcast ? ROOM_MODE.BROADCAST : ROOM_MODE.ONE_ON_1
  );
  const [sourceLang, setSourceLang] = useState(
    initialSourceLang && SOURCE_LANGUAGES.some((l) => l.code === initialSourceLang)
      ? initialSourceLang
      : "vi-VN"
  );
  const [targetLangs, setTargetLangs] = useState<string[]>(() => {
    const resolvedSource =
      initialSourceLang && SOURCE_LANGUAGES.some((l) => l.code === initialSourceLang)
        ? initialSourceLang
        : "vi-VN";
    const validDefaults = (initialTargetLangs ?? []).filter(
      (code) =>
        code !== resolvedSource &&
        TARGET_LANGUAGES.some((lang) => lang.code === code)
    );
    if (validDefaults.length > 0) {
      return validDefaults.slice(0, maxTargetLanguages);
    }
    return ["en-US", "ja-JP", "ko-KR"]
      .filter((code) => code !== resolvedSource)
      .slice(0, maxTargetLanguages);
  });
  const [allowTranscriptDownload, setAllowTranscriptDownload] = useState(
    allowListenerDownload
  );
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  // Sync form controls whenever entitlements hydrate from GET /api/v1/users/me.
  useEffect(() => {
    if (!allowBroadcast && mode === ROOM_MODE.BROADCAST) {
      setMode(ROOM_MODE.ONE_ON_1);
    }
  }, [allowBroadcast, mode]);

  useEffect(() => {
    setTargetLangs((prev) =>
      prev.length > maxTargetLanguages ? prev.slice(0, maxTargetLanguages) : prev
    );
  }, [maxTargetLanguages]);

  useEffect(() => {
    if (!allowListenerDownload) {
      setAllowTranscriptDownload(false);
    }
  }, [allowListenerDownload]);

  const availableTargetLanguages = TARGET_LANGUAGES.filter(
    (lang) => lang.code !== sourceLang
  );
  const isLimitReached = targetLangs.length >= maxTargetLanguages;

  const handleSourceLangChange = (nextSource: string) => {
    setSourceLang(nextSource);
    setTargetLangs((prev) => prev.filter((code) => code !== nextSource));
  };

  const toggleTargetLang = (code: string) => {
    setErrorMessage(null);
    setTargetLangs((prev) => {
      if (prev.includes(code)) {
        return prev.filter((item) => item !== code);
      }
      if (prev.length >= maxTargetLanguages) {
        return prev;
      }
      return [...prev, code];
    });
  };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (targetLangs.length === 0) {
      setErrorMessage(t("createRoom.errNoTarget"));
      return;
    }

    const trimmedPasscode = allowRoomPasscode ? passcode.trim() : "";
    if (trimmedPasscode && trimmedPasscode.length < 4) {
      setErrorMessage(t("createRoom.errShortPasscode"));
      return;
    }

    onCreateRoom({
      title: title.trim(),
      mode,
      sourceLang,
      targetLangs,
      ...(trimmedPasscode ? { passcode: trimmedPasscode } : {}),
      allowTranscriptDownload: allowListenerDownload ? allowTranscriptDownload : false,
    });
    setTitle("");
    setPasscode("");
  };

  return (
    <section className="rounded-xl border border-border bg-card p-5 shadow-sm sm:p-6">
      <form onSubmit={handleSubmit} className="space-y-5">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-base font-bold text-foreground">{t("createRoom.title")}</h2>
            <p className="text-xs text-muted-foreground">
              {t("createRoom.subtitle", { max: maxTargetLanguages })}
              {maxDurationMinutes !== null && " "}
              {maxDurationMinutes !== null && (
                <span className="whitespace-nowrap font-medium text-amber-700">
                  {t("createRoom.limitHint", {
                    plan: planCode ?? PLAN_CODE.FREE,
                    minutes: maxDurationMinutes,
                  })}
                </span>
              )}
            </p>
          </div>
          <span className="inline-flex shrink-0 items-center self-start whitespace-nowrap rounded-full bg-indigo-50 px-2.5 py-1 text-xs font-semibold text-indigo-700 tabular-nums">
            {t("createRoom.selectedCount", {
              count: targetLangs.length,
              max: maxTargetLanguages,
            })}
          </span>
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label
              htmlFor="room-title"
              className="block text-xs font-semibold text-foreground"
            >
              {t("createRoom.roomTitleLabel")}
            </label>
            <input
              id="room-title"
              type="text"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t("createRoom.roomTitlePlaceholder")}
              className="flex h-10 w-full rounded-lg border border-border bg-background px-3.5 text-sm text-foreground placeholder:text-muted-foreground/60 focus-visible:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/20"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="source-lang"
              className="block text-xs font-semibold text-foreground"
            >
              {t("createRoom.sourceLangLabel")}
            </label>
            <select
              id="source-lang"
              value={sourceLang}
              onChange={(e) => handleSourceLangChange(e.target.value)}
              className="flex h-10 w-full rounded-lg border border-border bg-background px-3 text-sm text-foreground focus-visible:border-primary focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/20"
            >
              {SOURCE_LANGUAGES.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {"labelKey" in lang && lang.labelKey ? t(lang.labelKey) : lang.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-semibold text-foreground">
            {t("createRoom.roomModeLabel")}
          </span>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <button
              type="button"
              disabled={!allowBroadcast}
              onClick={() => allowBroadcast && setMode(ROOM_MODE.BROADCAST)}
              aria-pressed={mode === ROOM_MODE.BROADCAST}
              className={cn(
                "flex items-start gap-3 rounded-xl p-3.5 text-left transition-all",
                !allowBroadcast
                  ? "cursor-not-allowed border border-border bg-muted/60 opacity-70"
                  : mode === ROOM_MODE.BROADCAST
                    ? "border-2 border-indigo-600 bg-indigo-50/50"
                    : "border border-border bg-background hover:border-slate-300"
              )}
            >
              <span
                className={cn(
                  "mt-0.5 flex h-4 w-4 shrink-0 rounded-full bg-white",
                  mode === ROOM_MODE.BROADCAST
                    ? "border-4 border-indigo-600"
                    : "border border-slate-300"
                )}
              />
              <div className="min-w-0 flex-1">
                <div className="flex items-center justify-between gap-2">
                  <p className="text-xs font-bold text-foreground">
                    {t("createRoom.broadcastTitle")}
                  </p>
                  {!allowBroadcast && (
                    <span className="inline-flex shrink-0 items-center gap-0.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                      <Lock className="h-2.5 w-2.5" />
                      {PLAN_CODE.PRO}+
                    </span>
                  )}
                </div>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {allowBroadcast
                    ? t("createRoom.broadcastActiveDesc", {
                        maxListeners: maxListeners.toLocaleString(locale === "en" ? "en-US" : "vi-VN"),
                      })
                    : t("createRoom.broadcastLockedDesc", { plan: PLAN_CODE.PRO })}
                </p>
              </div>
            </button>

            <button
              type="button"
              onClick={() => setMode(ROOM_MODE.ONE_ON_1)}
              aria-pressed={mode === ROOM_MODE.ONE_ON_1}
              className={cn(
                "flex items-start gap-3 rounded-xl p-3.5 text-left transition-all",
                mode === ROOM_MODE.ONE_ON_1
                  ? "border-2 border-indigo-600 bg-indigo-50/50"
                  : "border border-border bg-background hover:border-slate-300"
              )}
            >
              <span
                className={cn(
                  "mt-0.5 flex h-4 w-4 shrink-0 rounded-full bg-white",
                  mode === ROOM_MODE.ONE_ON_1
                    ? "border-4 border-indigo-600"
                    : "border border-slate-300"
                )}
              />
              <div>
                <p className="text-xs font-bold text-foreground">
                  {t("createRoom.oneOnOneTitle")}
                </p>
                <p className="mt-0.5 text-[11px] text-muted-foreground">
                  {t("createRoom.oneOnOneDesc")}
                </p>
              </div>
            </button>
          </div>
        </div>

        <div className="space-y-2">
          <span className="block text-xs font-semibold text-foreground">
            {t("createRoom.targetLangsLabel", { max: maxTargetLanguages })}
          </span>
          <div className="flex flex-wrap gap-2">
            {availableTargetLanguages.map((lang) => {
              const isSelected = targetLangs.includes(lang.code);
              const isDisabled = !isSelected && isLimitReached;

              return (
                <button
                  key={lang.code}
                  type="button"
                  disabled={isDisabled}
                  aria-pressed={isSelected}
                  onClick={() => toggleTargetLang(lang.code)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full px-3 py-1.5 text-xs transition-all",
                    isSelected
                      ? "border border-indigo-600 bg-indigo-600 font-semibold text-white shadow-sm"
                      : isDisabled
                        ? "cursor-not-allowed border border-border bg-muted font-medium text-muted-foreground/50"
                        : "border border-border bg-background font-medium text-foreground hover:border-indigo-400 hover:text-indigo-600"
                  )}
                >
                  {isSelected && <Check className="h-3 w-3" />}
                  <span>{"labelKey" in lang && lang.labelKey ? t(lang.labelKey) : lang.label}</span>
                </button>
              );
            })}
          </div>
          {errorMessage && (
            <p role="alert" className="text-xs font-medium text-destructive">
              {errorMessage}
            </p>
          )}
        </div>

        <div className="space-y-1.5">
          <div className="flex items-center gap-2">
            <label htmlFor="create-room-passcode" className="text-xs font-semibold text-foreground">
              {t("createRoom.passcodeLabel")}
            </label>
            {!allowRoomPasscode && (
              <span className="inline-flex items-center gap-0.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                <Lock className="h-2.5 w-2.5" />
                {PLAN_CODE.PRO}+
              </span>
            )}
          </div>
          <input
            id="create-room-passcode"
            type="password"
            disabled={!allowRoomPasscode}
            maxLength={32}
            placeholder={
              allowRoomPasscode
                ? t("createRoom.passcodePlaceholderEnabled")
                : t("createRoom.passcodePlaceholderLocked")
            }
            value={allowRoomPasscode ? passcode : ""}
            onChange={(e) => setPasscode(e.target.value)}
            className="h-10 w-full rounded-lg border border-border bg-background px-3 text-xs text-foreground placeholder:text-muted-foreground/60 focus-visible:border-primary focus-visible:outline-none disabled:cursor-not-allowed disabled:bg-muted"
          />
        </div>

        <div className="flex flex-col gap-4 border-t border-border/60 pt-4 sm:flex-row sm:items-center sm:justify-between">
          <label
            className={cn(
              "flex items-center gap-2.5 text-xs text-muted-foreground",
              allowListenerDownload ? "cursor-pointer" : "cursor-not-allowed opacity-70"
            )}
          >
            <input
              type="checkbox"
              disabled={!allowListenerDownload}
              checked={allowListenerDownload ? allowTranscriptDownload : false}
              onChange={(e) => setAllowTranscriptDownload(e.target.checked)}
              className="h-4 w-4 shrink-0 rounded border-border text-primary focus:ring-primary/20"
            />
            <span>{t("createRoom.allowDownloadLabel")}</span>
            {!allowListenerDownload && (
              <span className="inline-flex shrink-0 items-center gap-0.5 rounded bg-amber-100 px-1.5 py-0.5 text-[10px] font-semibold text-amber-800">
                <Lock className="h-2.5 w-2.5" />
                {PLAN_CODE.BUSINESS}+
              </span>
            )}
          </label>

          <button
            type="submit"
            className="inline-flex h-11 shrink-0 items-center justify-center gap-2 whitespace-nowrap rounded-lg bg-gradient-to-r from-indigo-600 to-indigo-700 px-5 text-sm font-semibold text-white shadow-md shadow-indigo-600/20 transition-all hover:opacity-95"
          >
            <Play className="h-4 w-4 fill-current" />
            <span>{t("createRoom.submitBtn")}</span>
          </button>
        </div>
      </form>
    </section>
  );
}
