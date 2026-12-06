"use client";

import React, { useState } from "react";
import { Download, Loader2, Lock } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { startUrlDownload } from "@/lib/download";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import {
  TRANSCRIPT_EXPORT_FORMATS,
  type TranscriptExportFormat,
  getTranscriptDownloadUrl,
} from "@/lib/room-api";

interface TranscriptDownloadPanelProps {
  roomId?: string;
  /** Languages offered for the per-language subtitle formats (SRT/VTT). */
  languages: string[];
  /**
   * The Host's current plan formats, used only to mark locked buttons. Omitted for Listeners.
   * Locked formats stay clickable: the export snapshot taken when the room ended may still
   * allow them, and the server has the final say.
   */
  planFormats?: readonly string[];
  /** Listener ephemeral token; the Host uses its own session. */
  ephemeralToken?: string;
  /** Explicit list of formats to show (SCR-07 public share page); hides Host lock UI. */
  allowedFormats?: readonly TranscriptExportFormat[];
  /** Custom download URL resolver (SCR-07 public share page). */
  requestDownloadUrl?: (
    format: TranscriptExportFormat,
    lang: string | null
  ) => Promise<{ downloadUrl: string }>;
}

export function TranscriptDownloadPanel({
  roomId = "",
  languages,
  planFormats,
  ephemeralToken,
  allowedFormats,
  requestDownloadUrl,
}: TranscriptDownloadPanelProps) {
  const t = useDomainTranslator(roomsMessages);
  const [subtitleLang, setSubtitleLang] = useState(languages[0] ?? "");
  const [busyFormat, setBusyFormat] = useState<TranscriptExportFormat | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const visibleFormats = allowedFormats ?? TRANSCRIPT_EXPORT_FORMATS;
  const isLocked = (format: TranscriptExportFormat) =>
    !allowedFormats && planFormats !== undefined && !planFormats.includes(format);
  const hasLockedFormat = visibleFormats.some(isLocked);

  const handleDownload = async (format: TranscriptExportFormat) => {
    setBusyFormat(format);
    setErrorMessage(null);
    try {
      const lang = subtitleLang || null;
      const { downloadUrl } = requestDownloadUrl
        ? await requestDownloadUrl(format, lang)
        : await getTranscriptDownloadUrl(roomId, { format, lang }, ephemeralToken);
      startUrlDownload(downloadUrl);
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("transcript.downloadError")));
    } finally {
      setBusyFormat(null);
    }
  };

  return (
    <section className="rounded-xl border border-border bg-background p-4">
      <h2 className="text-sm font-bold text-foreground">{t("transcript.downloadTitle")}</h2>

      {languages.length > 1 && (
        <label className="mt-3 flex flex-col gap-1 text-xs text-muted-foreground">
          <span>{t("transcript.subtitleLangLabel")}</span>
          <select
            value={subtitleLang}
            onChange={(e) => setSubtitleLang(e.target.value)}
            className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs font-medium text-foreground focus-visible:border-primary focus-visible:outline-none"
          >
            {languages.map((code) => (
              <option key={code} value={code}>
                {code}
              </option>
            ))}
          </select>
        </label>
      )}

      <div className="mt-3 flex flex-wrap gap-2">
        {visibleFormats.map((format) => {
          const locked = isLocked(format);
          return (
            <button
              key={format}
              type="button"
              disabled={busyFormat !== null}
              onClick={() => void handleDownload(format)}
              aria-label={t("transcript.downloadAria", { format: format.toUpperCase() })}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-card px-3 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
            >
              {busyFormat === format ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : locked ? (
                <Lock
                  className="h-3.5 w-3.5 text-amber-600"
                  aria-label={t("transcript.formatLockedAria")}
                />
              ) : (
                <Download className="h-3.5 w-3.5" />
              )}
              <span>.{format}</span>
            </button>
          );
        })}
      </div>

      {hasLockedFormat && (
        <p className="mt-2 text-[11px] leading-relaxed text-muted-foreground">
          {t("transcript.formatLockedHint")}
        </p>
      )}
      {errorMessage && (
        <p role="alert" className="mt-2 text-xs font-medium text-destructive">
          {errorMessage}
        </p>
      )}
    </section>
  );
}
