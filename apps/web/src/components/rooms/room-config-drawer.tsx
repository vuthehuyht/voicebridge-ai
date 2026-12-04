"use client";

import React from "react";
import { Check, Globe2 } from "lucide-react";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { RoomItem } from "@/lib/room-api";
import { cn } from "@/lib/utils";

export const AVAILABLE_TARGET_LANGS = [
  { code: "vi-VN", label: "Vietnamese" },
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
];

function targetLangLabel(code: string): string {
  return AVAILABLE_TARGET_LANGS.find((lang) => lang.code === code)?.label ?? code;
}

interface RoomConfigDrawerProps {
  room: RoomItem;
  /** Config is only editable in the IDLE lobby; it is frozen from START onwards. */
  isLocked: boolean;
  isBusy: boolean;
  selectedLangs: string[];
  onToggleLang: (code: string) => void;
  onSaveLanguages: () => void;
  onToggleDownloadPermission: () => void;
}

export function RoomConfigDrawer({
  room,
  isLocked,
  isBusy,
  selectedLangs,
  onToggleLang,
  onSaveLanguages,
  onToggleDownloadPermission,
}: RoomConfigDrawerProps) {
  const t = useDomainTranslator(roomsMessages);
  const resolveLangLabel = (code: string) =>
    code === "vi-VN" ? t("config.langVi") : targetLangLabel(code);

  return (
    <div className="mt-3 flex flex-col gap-3 border-t border-border pt-3 lg:flex-row lg:items-center lg:justify-between">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 text-xs font-semibold text-foreground">
          <Globe2 className="h-3.5 w-3.5 text-indigo-600" />
          {t("config.targetLangsLabel", { sourceLang: room.sourceLang })}
        </span>
        {isLocked
          ? room.targetLangs.map((code) => (
              <span
                key={code}
                className="inline-flex items-center rounded-full border border-border bg-muted px-2.5 py-1 text-xs font-medium text-foreground"
              >
                {resolveLangLabel(code)}
              </span>
            ))
          : AVAILABLE_TARGET_LANGS.filter((lang) => lang.code !== room.sourceLang).map((lang) => {
              const active = selectedLangs.includes(lang.code);
              return (
                <button
                  key={lang.code}
                  type="button"
                  disabled={isBusy}
                  onClick={() => onToggleLang(lang.code)}
                  className={cn(
                    "inline-flex items-center gap-1 rounded-full border px-2.5 py-1 text-xs font-medium transition-colors disabled:opacity-50",
                    active
                      ? "border-indigo-600 bg-indigo-600 text-white"
                      : "border-border bg-background text-foreground hover:bg-muted"
                  )}
                >
                  {active && <Check className="h-3 w-3" />}
                  <span>{resolveLangLabel(lang.code)}</span>
                </button>
              );
            })}
        {!isLocked && (
          <button
            type="button"
            disabled={isBusy || selectedLangs.length === 0}
            onClick={onSaveLanguages}
            className="inline-flex h-8 items-center rounded-lg bg-indigo-600 px-3 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {t("config.saveLanguages")}
          </button>
        )}
      </div>

      <div className="flex items-center gap-2.5">
        <span className="text-xs text-muted-foreground">{t("config.downloadLabel")}</span>
        <button
          type="button"
          disabled={isLocked || isBusy}
          onClick={onToggleDownloadPermission}
          className={cn(
            "h-8 rounded-lg px-3 text-xs font-semibold transition-colors disabled:opacity-50",
            room.allowListenerDownload
              ? "bg-emerald-600 text-white hover:bg-emerald-700"
              : "border border-border bg-background text-foreground hover:bg-muted"
          )}
        >
          {room.allowListenerDownload ? t("config.downloadEnabled") : t("config.downloadLocked")}
        </button>
      </div>
    </div>
  );
}
