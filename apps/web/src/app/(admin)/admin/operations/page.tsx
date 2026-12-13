"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { RefreshCw } from "lucide-react";
import {
  AdminAuditLogsTab,
  type AuditFilters,
} from "@/components/admin/admin-audit-logs-tab";
import { AdminConfirmReasonModal } from "@/components/admin/admin-confirm-reason-modal";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import { AdminLiveRoomsTab } from "@/components/admin/admin-live-rooms-tab";
import { AdminSystemOpsTab } from "@/components/admin/admin-system-ops-tab";
import { AuditLogDiffModal } from "@/components/admin/audit-log-diff-modal";
import {
  exportAdminAuditLogsCsv,
  forceEndAdminRoom,
  getAdminKillswitch,
  getAdminSystemBanner,
  getAdminWorkerHealth,
  listAdminAuditLogs,
  listAdminLiveRooms,
  type AdminAuditLogItem,
  type AdminKillswitchStateResponse,
  type AdminLiveRoomItem,
  type AdminWorkerHealthResponse,
  type SystemBannerResponse,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

type OpsTab = "liveRooms" | "systemOps" | "auditLogs";

const EMPTY_AUDIT_FILTERS: AuditFilters = {
  q: "",
  action: "",
  dateFrom: "",
  dateTo: "",
};

export default function AdminOperationsPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [tab, setTab] = useState<OpsTab>("liveRooms");
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();
  const [feedbackMsg, setFeedbackMsg] = useLocalizedMessage();

  const [appliedRoomQ, setAppliedRoomQ] = useState("");
  const [liveRooms, setLiveRooms] = useState<AdminLiveRoomItem[]>([]);
  const [forceEndingRoom, setForceEndingRoom] = useState<AdminLiveRoomItem | null>(null);

  const [workers, setWorkers] = useState<AdminWorkerHealthResponse | null>(null);
  const [killswitch, setKillswitch] = useState<AdminKillswitchStateResponse | null>(null);
  const [banner, setBanner] = useState<SystemBannerResponse | null>(null);

  const [appliedAudit, setAppliedAudit] = useState<AuditFilters>(EMPTY_AUDIT_FILTERS);
  const [auditPage, setAuditPage] = useState(1);
  const [auditLogs, setAuditLogs] = useState<AdminAuditLogItem[]>([]);
  const [auditTotal, setAuditTotal] = useState(0);
  const [auditTotalPages, setAuditTotalPages] = useState(1);
  const [inspectingLog, setInspectingLog] = useState<AdminAuditLogItem | null>(null);
  const [isExporting, setIsExporting] = useState(false);

  const [modalError, setModalError] = useLocalizedMessage();
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadCurrentTab = useCallback(async () => {
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      if (tab === "liveRooms") {
        const res = await listAdminLiveRooms({ q: appliedRoomQ.trim() || undefined });
        if (requestId !== requestIdRef.current) return;
        setLiveRooms(res.items);
      } else if (tab === "systemOps") {
        const [wRes, ksRes, bRes] = await Promise.all([
          getAdminWorkerHealth(),
          getAdminKillswitch(),
          getAdminSystemBanner(),
        ]);
        if (requestId !== requestIdRef.current) return;
        setWorkers(wRes);
        setKillswitch(ksRes);
        setBanner(bRes);
      } else {
        const res = await listAdminAuditLogs({
          q: appliedAudit.q.trim() || undefined,
          action: appliedAudit.action.trim() || undefined,
          dateFrom: appliedAudit.dateFrom ? `${appliedAudit.dateFrom}T00:00:00Z` : undefined,
          dateTo: appliedAudit.dateTo ? `${appliedAudit.dateTo}T23:59:59.999Z` : undefined,
          page: auditPage,
          pageSize: 20,
        });
        if (requestId !== requestIdRef.current) return;
        setAuditLogs(res.items);
        setAuditTotal(res.total);
        setAuditTotalPages(res.totalPages);
      }
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      setErrorMsg(adminApiError(error, "operations.loadError"));
    } finally {
      if (requestId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [tab, appliedRoomQ, appliedAudit, auditPage, setErrorMsg]);

  useEffect(() => {
    void loadCurrentTab();
  }, [loadCurrentTab]);

  const handleForceEnd = async (reason: string) => {
    if (!forceEndingRoom || isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      await forceEndAdminRoom(forceEndingRoom.id, reason);
      setLiveRooms((prev) => prev.filter((r) => r.id !== forceEndingRoom.id));
      setForceEndingRoom(null);
      setFeedbackMsg(adminText("operations.live.forceEndSuccess"));
    } catch (error) {
      setModalError(adminApiError(error, "operations.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleExportAuditCsv = async () => {
    if (isExporting) return;
    setIsExporting(true);
    setErrorMsg(null);
    try {
      const blob = await exportAdminAuditLogsCsv({
        q: appliedAudit.q.trim() || undefined,
        action: appliedAudit.action.trim() || undefined,
        dateFrom: appliedAudit.dateFrom ? `${appliedAudit.dateFrom}T00:00:00Z` : undefined,
        dateTo: appliedAudit.dateTo ? `${appliedAudit.dateTo}T23:59:59.999Z` : undefined,
      });
      const url = URL.createObjectURL(blob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = "voicebridge-admin-audit-logs.csv";
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setErrorMsg(adminApiError(error, "operations.audit.exportError"));
    } finally {
      setIsExporting(false);
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{t("operations.title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("operations.subtitle")}</p>
        </div>

        <div className="flex items-center gap-2">
          <div className="inline-flex rounded-xl border border-border bg-slate-50 p-1">
            {(["liveRooms", "systemOps", "auditLogs"] as const).map((key) => (
              <button
                key={key}
                type="button"
                onClick={() => setTab(key)}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
                  tab === key
                    ? "bg-white text-slate-900 shadow-xs"
                    : "text-slate-600 hover:text-slate-900"
                }`}
              >
                {t(`operations.tabs.${key}`)}
              </button>
            ))}
          </div>

          <button
            type="button"
            onClick={() => void loadCurrentTab()}
            disabled={isLoading}
            aria-label={tc("actions.retry")}
            className="inline-flex items-center rounded-xl border border-border bg-white p-2 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadCurrentTab()}
            className="rounded-lg bg-white px-3 py-1 font-semibold text-destructive shadow-xs"
          >
            {tc("actions.retry")}
          </button>
        </div>
      )}

      {feedbackMsg && (
        <div className="rounded-2xl border border-emerald-200 bg-emerald-50 px-4 py-3 text-xs font-medium text-emerald-800">
          {feedbackMsg}
        </div>
      )}

      {tab === "liveRooms" && (
        <AdminLiveRoomsTab
          rooms={liveRooms}
          isLoading={isLoading}
          onApplySearch={(q) => setAppliedRoomQ(q)}
          onForceEndClick={(room) => {
            setModalError(null);
            setForceEndingRoom(room);
          }}
        />
      )}

      {tab === "systemOps" && (
        <AdminSystemOpsTab
          workers={workers}
          initialKillswitch={killswitch}
          initialBanner={banner}
          onSuccessFeedback={(msg) => setFeedbackMsg(msg)}
        />
      )}

      {tab === "auditLogs" && (
        <AdminAuditLogsTab
          logs={auditLogs}
          page={auditPage}
          total={auditTotal}
          totalPages={auditTotalPages}
          isLoading={isLoading}
          isExporting={isExporting}
          onApplyFilters={(filters) => {
            setAuditPage(1);
            setAppliedAudit(filters);
          }}
          onPageChange={setAuditPage}
          onExportCsv={() => void handleExportAuditCsv()}
          onInspectDiff={(log) => setInspectingLog(log)}
        />
      )}

      <AdminConfirmReasonModal
        isOpen={forceEndingRoom !== null}
        title={
          forceEndingRoom
            ? `${t("operations.live.forceEndTitle")}: ${forceEndingRoom.roomCode}`
            : ""
        }
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setForceEndingRoom(null);
        }}
        onConfirm={handleForceEnd}
      />

      <AuditLogDiffModal log={inspectingLog} onClose={() => setInspectingLog(null)} />
    </div>
  );
}
