"use client";

import React, { useEffect, useState } from "react";
import { Download, Loader2, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { formatCredits, parseDecimalNumber } from "@/lib/utils";
import { type SessionBreakdownResponse, downloadSessionBreakdownCsv } from "@/lib/wallet-api";

interface SessionBreakdownModalProps {
  breakdown: SessionBreakdownResponse;
  onClose: () => void;
}

export function SessionBreakdownModal({ breakdown, onClose }: SessionBreakdownModalProps) {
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
      setCsvError(apiErrorMessage(error, "Không thể tải file CSV đối soát phiên."));
    } finally {
      setIsDownloadingCsv(false);
    }
  };

  const costCells: { label: string; credits: string }[] = [
    { label: "STT", credits: breakdown.sttCredits },
    { label: "MT Dịch", credits: breakdown.mtCredits },
    { label: "TTS Giọng nói", credits: breakdown.ttsCredits },
    { label: "Người nghe", credits: breakdown.listenerCredits },
  ];

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Bảng kê đối soát phiên dịch"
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
              Đối soát phiên: {breakdown.roomTitle}
            </h3>
            <p className="text-xs text-muted-foreground">
              Mã phòng: {breakdown.roomId} · Tổng trừ:{" "}
              {formatCredits(parseDecimalNumber(breakdown.totalCredits))}
            </p>
          </div>
          <button
            type="button"
            aria-label="Đóng bảng kê"
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
        <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
          {costCells.map(({ label, credits }) => (
            <div key={label} className="rounded-lg border border-border p-3 text-xs">
              <p className="text-muted-foreground">{label}</p>
              <p className="mt-1 font-bold">{formatCredits(parseDecimalNumber(credits))}</p>
            </div>
          ))}
        </div>

        {breakdown.intervals.length > 0 && (
          <div className="mt-4 max-h-56 overflow-y-auto rounded-lg border border-border">
            <table className="w-full text-left text-[11px]">
              <thead className="sticky top-0 bg-muted text-muted-foreground">
                <tr>
                  <th className="px-3 py-2">#</th>
                  <th className="px-3 py-2">Thời lượng (s)</th>
                  <th className="px-3 py-2">Người-giây</th>
                  <th className="px-3 py-2">Ký tự MT/TTS</th>
                  <th className="px-3 py-2 text-right">Trừ (Cr)</th>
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
            <span>Xuất CSV</span>
          </button>
        </div>
      </div>
    </div>
  );
}
