"use client";

import React, { useState } from "react";
import { Download } from "lucide-react";
import type { AdminAuditLogItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";

export interface AuditFilters {
  q: string;
  action: string;
  dateFrom: string;
  dateTo: string;
}

interface AdminAuditLogsTabProps {
  logs: AdminAuditLogItem[];
  page: number;
  total: number;
  totalPages: number;
  isLoading: boolean;
  isExporting: boolean;
  onApplyFilters: (filters: AuditFilters) => void;
  onPageChange: (nextPage: number) => void;
  onExportCsv: () => void;
  onInspectDiff: (log: AdminAuditLogItem) => void;
}

export function AdminAuditLogsTab({
  logs,
  page,
  total,
  totalPages,
  isLoading,
  isExporting,
  onApplyFilters,
  onPageChange,
  onExportCsv,
  onInspectDiff,
}: AdminAuditLogsTabProps) {
  const t = useDomainTranslator(adminMessages);
  const [auditQ, setAuditQ] = useState("");
  const [auditAction, setAuditAction] = useState("");
  const [auditDateFrom, setAuditDateFrom] = useState("");
  const [auditDateTo, setAuditDateTo] = useState("");

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          onApplyFilters({
            q: auditQ,
            action: auditAction,
            dateFrom: auditDateFrom,
            dateTo: auditDateTo,
          });
        }}
        className="grid gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs sm:grid-cols-2 lg:grid-cols-6"
      >
        <input
          type="text"
          value={auditQ}
          onChange={(e) => setAuditQ(e.target.value)}
          placeholder={t("operations.audit.searchPlaceholder")}
          className="rounded-xl border border-border px-3 py-1.5 text-xs lg:col-span-2"
        />
        <input
          type="text"
          value={auditAction}
          onChange={(e) => setAuditAction(e.target.value)}
          placeholder={t("operations.audit.actionPlaceholder")}
          className="rounded-xl border border-border px-3 py-1.5 text-xs"
        />
        <input
          type="date"
          aria-label={t("period.startLabel")}
          value={auditDateFrom}
          onChange={(e) => setAuditDateFrom(e.target.value)}
          className="rounded-xl border border-border px-3 py-1.5 text-xs"
        />
        <input
          type="date"
          aria-label={t("period.endLabel")}
          value={auditDateTo}
          onChange={(e) => setAuditDateTo(e.target.value)}
          className="rounded-xl border border-border px-3 py-1.5 text-xs"
        />
        <div className="flex gap-2">
          <button
            type="submit"
            className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
          >
            {t("operations.live.searchButton")}
          </button>
          <button
            type="button"
            onClick={onExportCsv}
            disabled={isExporting}
            className="inline-flex items-center gap-1 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            <Download className="h-3.5 w-3.5" />
            <span>{t("operations.audit.exportCsv")}</span>
          </button>
        </div>
      </form>

      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        {isLoading ? (
          <div className="h-24 animate-pulse rounded-xl bg-slate-100" />
        ) : logs.length === 0 ? (
          <p className="py-8 text-center text-xs text-muted-foreground">
            {t("operations.audit.empty")}
          </p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-border text-muted-foreground">
                <tr>
                  <th className="py-2 pr-4 font-semibold">{t("operations.audit.table.time")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.audit.table.admin")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.audit.table.action")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.audit.table.target")}</th>
                  <th className="py-2 pr-4 font-semibold">{t("operations.audit.table.reason")}</th>
                  <th className="py-2 text-right font-semibold">
                    {t("operations.audit.table.actions")}
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {logs.map((log) => (
                  <tr key={log.id}>
                    <td className="py-3 pr-4 text-[11px] text-slate-600">
                      {new Date(log.createdAt).toLocaleString()}
                    </td>
                    <td className="py-3 pr-4">{log.adminEmail ?? log.adminId ?? "—"}</td>
                    <td className="py-3 pr-4 font-mono font-bold text-indigo-700">{log.action}</td>
                    <td className="py-3 pr-4 font-mono text-[11px]">
                      {log.targetType}: {log.targetId}
                    </td>
                    <td className="py-3 pr-4 text-slate-700">{log.reason}</td>
                    <td className="py-3 text-right">
                      <button
                        type="button"
                        onClick={() => onInspectDiff(log)}
                        className="rounded-xl border border-border bg-white px-2.5 py-1 text-[11px] font-semibold text-foreground hover:bg-muted"
                      >
                        {t("operations.audit.inspectDiff")}
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}

        <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
          <span>
            {t("operations.audit.pagination", {
              page,
              totalPages,
              total,
            })}
          </span>
          <div className="flex gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => onPageChange(Math.max(1, page - 1))}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.prevPage")}
            </button>
            <button
              type="button"
              disabled={page >= totalPages || isLoading}
              onClick={() => onPageChange(page + 1)}
              className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground disabled:opacity-50"
            >
              {t("hosts.nextPage")}
            </button>
          </div>
        </div>
      </section>
    </div>
  );
}
