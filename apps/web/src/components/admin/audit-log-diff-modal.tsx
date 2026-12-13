"use client";

import React, { useEffect } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import type { AdminAuditLogItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";

interface AuditLogDiffModalProps {
  log: AdminAuditLogItem | null;
  onClose: () => void;
}

export function AuditLogDiffModal({ log, onClose }: AuditLogDiffModalProps) {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);

  useEffect(() => {
    if (!log) return;
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [log, onClose]);

  if (!log) return null;

  // Portal to body: a fixed overlay inside a `space-y-*` page wrapper picks up its child
  // margin-top and leaves a strip of the page uncovered.
  return createPortal(
    <div
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
      role="dialog"
      aria-modal="true"
      aria-labelledby="audit-diff-modal-title"
    >
      <div className="w-full max-w-2xl rounded-2xl border border-border bg-white p-5 shadow-xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h2 id="audit-diff-modal-title" className="text-base font-bold text-slate-900">
              {t("operations.diffModal.title")}: {log.action}
            </h2>
            <p className="mt-1 text-xs text-muted-foreground">
              {log.targetType} ({log.targetId}) · {log.adminEmail ?? log.adminId ?? "—"} ·{" "}
              {log.ipAddress ?? "—"}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label={tc("actions.close")}
            className="rounded-lg p-1 text-muted-foreground transition-colors hover:bg-muted"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mt-3 rounded-xl bg-slate-50 px-3 py-2 text-xs text-slate-700">
          {log.reason}
        </p>

        <div className="mt-4 grid gap-3 sm:grid-cols-2">
          <div>
            <h3 className="text-xs font-semibold text-slate-700">
              {t("operations.diffModal.beforeLabel")}
            </h3>
            <pre className="mt-1 max-h-64 overflow-auto rounded-xl border border-border bg-slate-50 p-3 font-mono text-[11px] text-slate-800">
              {log.beforeJson
                ? JSON.stringify(log.beforeJson, null, 2)
                : t("operations.diffModal.emptyJson")}
            </pre>
          </div>
          <div>
            <h3 className="text-xs font-semibold text-slate-700">
              {t("operations.diffModal.afterLabel")}
            </h3>
            <pre className="mt-1 max-h-64 overflow-auto rounded-xl border border-border bg-slate-50 p-3 font-mono text-[11px] text-slate-800">
              {log.afterJson
                ? JSON.stringify(log.afterJson, null, 2)
                : t("operations.diffModal.emptyJson")}
            </pre>
          </div>
        </div>
      </div>
    </div>,
    document.body

  );
}
