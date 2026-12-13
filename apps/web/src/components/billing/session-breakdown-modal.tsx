"use client";

import React, { useEffect, useState } from "react";
import { Download, Loader2, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { billingMessages } from "@/lib/i18n/messages/billing";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { type SessionBreakdownResponse, downloadSessionBreakdownCsv } from "@/lib/wallet-api";

interface SessionBreakdownModalProps {
  breakdown: SessionBreakdownResponse;
  onClose: () => void;
}

export function SessionBreakdownModal({ breakdown, onClose }: SessionBreakdownModalProps) {
  const t = useDomainTranslator(billingMessages);
  const [isDownloadingCsv, setIsDownloadingCsv] = useState(false);
  const [csvError, setCsvError] = useState<string | null>(null);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const handleDownloadCsv = async () => {
    setIsDownloadingCsv(true);
    setCsvError(null);
    try {
      const blob = await downloadSessionBreakdownCsv(breakdown.roomId);
      saveBlobAs(blob, `session-breakdown-${breakdown.roomId}.csv`);
    } catch (error) {
      setCsvError(apiErrorMessage(error, t("breakdown.csvError")));
    } finally {
      setIsDownloadingCsv(false);
    }
  };

  const isTimeBasedOnly =
    parseDecimalNumber(breakdown.totalCredits) > 0 &&
    parseDecimalNumber(breakdown.mtCredits) === 0 &&
    parseDecimalNumber(breakdown.ttsCredits) === 0 &&
    parseDecimalNumber(breakdown.listenerCredits) === 0;

  const costCells: { label: string; credits: string; note?: string }[] = isTimeBasedOnly
    ? [
        {
          label: t("breakdown.cellSessionTime"),
          credits: breakdown.totalCredits,
          note: t("breakdown.sessionTimeNote"),
        },
      ]
    : [
        { label: "STT", credits: breakdown.sttCredits },
        { label: t("breakdown.cellMt"), credits: breakdown.mtCredits },
        { label: t("breakdown.cellTts"), credits: breakdown.ttsCredits },
        { label: t("breakdown.cellListeners"), credits: breakdown.listenerCredits },
      ];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("breakdown.dialogAria")}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-2xl rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <div className="flex items-center justify-between">
          <div>
            <h3 className="text-base font-bold text-foreground">
              {t("breakdown.title", { roomTitle: breakdown.roomTitle })}
            </h3>
            <p className="text-xs text-muted-foreground">
              {t("breakdown.subtitlePrefix")} {breakdown.roomId} · {t("breakdown.totalDeducted")}{" "}
              {formatCredits(parseDecimalNumber(breakdown.totalCredits))}
            </p>
          </div>
          <button
            type="button"
            aria-label={t("breakdown.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div
          className={
            isTimeBasedOnly
              ? "mt-4 grid grid-cols-1 gap-3"
              : "mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4"
          }
        >
          {costCells.map(({ label, credits, note }) => (
            <div key={label} className="rounded-lg border border-border p-3 text-xs">
              <p className="text-muted-foreground">{label}</p>
              <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(credits))}</p>
              {note && <p className="mt-1 text-[11px] text-muted-foreground">{note}</p>}
            </div>
          ))}
        </div>

        {breakdown.intervals.length > 0 && (
          <div className="mt-4 max-h-56 overflow-y-auto rounded-lg border border-border">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-muted text-muted-foreground">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">{t("breakdown.colDuration")}</th>
                  <th className="px-3 py-2">{t("breakdown.colListenerSec")}</th>
                  <th className="px-3 py-2">{t("breakdown.colChars")}</th>
                  <th className="px-3 py-2 text-right">{t("breakdown.colDeducted")}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border/60">
                {breakdown.intervals.map((iv) => (
                  <tr key={iv.intervalIndex}>
                    <td className="px-3 py-1.5 font-mono">{iv.intervalIndex}</td>
                    <td className="px-3 py-1.5 tabular-nums">{iv.durationSeconds}</td>
                    <td className="px-3 py-1.5 tabular-nums">{iv.listenerSeconds}</td>
                    <td className="px-3 py-1.5 tabular-nums">
                      {iv.mtCharacterCount} / {iv.ttsCharacterCount}
                    </td>
                    <td className="px-3 py-1.5 text-right font-semibold tabular-nums">
                      {formatCredits(parseDecimalNumber(iv.creditsDeducted))}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        {csvError && (
          <div
            role="alert"
            className="mt-4 rounded-lg border border-destructive/30 bg-destructive/10 px-3 py-2 text-xs font-medium text-destructive"
          >
            {csvError}
          </div>
        )}

        <div className="mt-4 flex justify-end">
          <button
            type="button"
            disabled={isDownloadingCsv}
            onClick={() => void handleDownloadCsv()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border px-3.5 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            {isDownloadingCsv ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>{t("breakdown.exportCsvBtn")}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
