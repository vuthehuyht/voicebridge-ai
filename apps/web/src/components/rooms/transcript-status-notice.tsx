"use client";

import React from "react";
import { Loader2, RefreshCw } from "lucide-react";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { TranscriptStatus } from "@/lib/room-api";
import { cn } from "@/lib/utils";

const STATUS_LABEL_KEY = {
  NONE: "transcript.status.NONE",
  PENDING: "transcript.status.PENDING",
  READY: "transcript.status.READY",
  FAILED: "transcript.status.FAILED",
  DELETED: "transcript.status.DELETED",
} as const;

const STATUS_HINT_KEY = {
  NONE: "transcript.hint.NONE",
  PENDING: "transcript.hint.PENDING",
  FAILED: "transcript.hint.FAILED",
  DELETED: "transcript.hint.DELETED",
} as const;

const STATUS_BADGE_CLASS: Record<TranscriptStatus, string> = {
  NONE: "bg-slate-100 text-slate-600",
  PENDING: "bg-amber-50 text-amber-700",
  READY: "bg-emerald-50 text-emerald-700",
  FAILED: "bg-red-50 text-red-700",
  DELETED: "bg-slate-100 text-slate-500",
};

export function TranscriptStatusBadge({ status }: { status: TranscriptStatus }) {
  const t = useDomainTranslator(roomsMessages);
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2.5 py-0.5 text-[11px] font-semibold",
        STATUS_BADGE_CLASS[status]
      )}
    >
      {t(STATUS_LABEL_KEY[status])}
    </span>
  );
}

/**
 * Explains why a transcript cannot be read or downloaded yet. Renders nothing once it is READY.
 * `onRefresh` is offered only while the export is still running; `isRefreshing` disables it and
 * shows a spinner so a click always gives visible feedback.
 */
export function TranscriptStatusNotice({
  status,
  onRefresh,
  isRefreshing = false,
}: {
  status: TranscriptStatus;
  onRefresh?: () => void;
  isRefreshing?: boolean;
}) {
  const t = useDomainTranslator(roomsMessages);
  if (status === "READY") {
    return null;
  }
  return (
    <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border bg-muted/40 p-3 text-xs text-muted-foreground">
      <span>{t(STATUS_HINT_KEY[status])}</span>
      {status === "PENDING" && onRefresh && (
        <button
          type="button"
          onClick={onRefresh}
          disabled={isRefreshing}
          className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-2.5 py-1 font-semibold text-foreground hover:bg-muted disabled:opacity-60"
        >
          {isRefreshing ? (
            <Loader2 className="h-3.5 w-3.5 animate-spin" />
          ) : (
            <RefreshCw className="h-3.5 w-3.5" />
          )}
          <span>{t("transcript.refreshButton")}</span>
        </button>
      )}
    </div>
  );
}
