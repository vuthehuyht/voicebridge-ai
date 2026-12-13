"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import { ShieldAlert, Trash2 } from "lucide-react";
import { AdminConfirmReasonModal } from "@/components/admin/admin-confirm-reason-modal";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import {
  clearAdminDeletedCooldown,
  clearAdminRateLimit,
  getAdminAntiAbuseDomains,
  listAdminDeletedCooldowns,
  listAdminRateLimits,
  updateAdminAntiAbuseDomains,
  type AdminAntiAbuseDomainsResponse,
  type AdminDeletedCooldownItem,
  type AdminRateLimitIpItem,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

type PendingAction =
  | { kind: "addDomain"; domain: string }
  | { kind: "removeDomain"; domain: string }
  | { kind: "unblockIp"; ip: string }
  | { kind: "clearCooldown"; recordId: string };

export function HostAntiAbusePanel() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);
  const cooldownRequestIdRef = useRef(0);

  const [domains, setDomains] = useState<AdminAntiAbuseDomainsResponse | null>(null);
  const [rateLimits, setRateLimits] = useState<AdminRateLimitIpItem[]>([]);
  const [cooldowns, setCooldowns] = useState<AdminDeletedCooldownItem[]>([]);
  const [domainInput, setDomainInput] = useState("");
  const [cooldownEmail, setCooldownEmail] = useState("");
  const [isLoading, setIsLoading] = useState(true);
  const [isCooldownLoading, setIsCooldownLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();
  const [modalError, setModalError] = useLocalizedMessage();
  const [feedbackMsg, setFeedbackMsg] = useLocalizedMessage();
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadAll = useCallback(async (emailFilter?: string) => {
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const [domRes, rlRes, cdRes] = await Promise.all([
        getAdminAntiAbuseDomains(),
        listAdminRateLimits(),
        listAdminDeletedCooldowns({ email: emailFilter, activeOnly: true }),
      ]);
      if (requestId !== requestIdRef.current) return;
      setDomains(domRes);
      setRateLimits(rlRes.items);
      setCooldowns(cdRes.items);
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      setErrorMsg(adminApiError(error, "antiAbuse.loadError"));
    } finally {
      if (requestId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, [setErrorMsg]);

  const loadRateLimits = useCallback(async () => {
    try {
      const rlRes = await listAdminRateLimits();
      setRateLimits(rlRes.items);
    } catch (error) {
      setErrorMsg(adminApiError(error, "antiAbuse.loadError"));
    }
  }, [setErrorMsg]);

  const loadCooldowns = useCallback(async (emailFilter?: string) => {
    const requestId = ++cooldownRequestIdRef.current;
    setIsCooldownLoading(true);
    setErrorMsg(null);
    try {
      const cdRes = await listAdminDeletedCooldowns({ email: emailFilter, activeOnly: true });
      if (requestId !== cooldownRequestIdRef.current) return;
      setCooldowns(cdRes.items);
    } catch (error) {
      if (requestId !== cooldownRequestIdRef.current) return;
      setErrorMsg(adminApiError(error, "antiAbuse.loadError"));
    } finally {
      if (requestId === cooldownRequestIdRef.current) {
        setIsCooldownLoading(false);
      }
    }
  }, [setErrorMsg]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  const handleConfirm = async (reason: string) => {
    if (!pendingAction || isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      const action = pendingAction;
      if (action.kind === "addDomain") {
        const updated = await updateAdminAntiAbuseDomains({
          addDomains: [action.domain],
          reason,
        });
        setDomains(updated);
        setDomainInput("");
      } else if (action.kind === "removeDomain") {
        const updated = await updateAdminAntiAbuseDomains({
          removeDomains: [action.domain],
          reason,
        });
        setDomains(updated);
      } else if (action.kind === "unblockIp") {
        await clearAdminRateLimit(action.ip, reason);
      } else {
        await clearAdminDeletedCooldown(action.recordId, reason);
      }
      setPendingAction(null);
      setFeedbackMsg(adminText("antiAbuse.actionSuccess"));
      if (action.kind === "unblockIp") {
        await loadRateLimits();
      } else if (action.kind === "clearCooldown") {
        await loadCooldowns(cooldownEmail);
      }
    } catch (error) {
      setModalError(adminApiError(error, "antiAbuse.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const modalTitle = (() => {
    if (!pendingAction) return "";
    switch (pendingAction.kind) {
      case "addDomain":
        return t("antiAbuse.addDomainModalTitle");
      case "removeDomain":
        return t("antiAbuse.removeDomainModalTitle");
      case "unblockIp":
        return t("antiAbuse.unblockIpModalTitle");
      case "clearCooldown":
        return t("antiAbuse.clearCooldownModalTitle");
    }
  })();

  return (
    <div className="space-y-6">
      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadAll(cooldownEmail)}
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

      {isLoading ? (
        <div className="animate-pulse rounded-2xl border border-border bg-white p-5">
          <div className="h-24 rounded-xl bg-slate-100" />
        </div>
      ) : (
        <>
          <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <h2 className="text-sm font-bold text-slate-900">
                  {t("antiAbuse.domainsTitle")}
                </h2>
                <p className="mt-1 text-xs text-muted-foreground">
                  {t("antiAbuse.domainsSubtitle")}
                </p>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  const cleaned = domainInput.trim().toLowerCase();
                  if (!cleaned) return;
                  setPendingAction({ kind: "addDomain", domain: cleaned });
                }}
                className="flex items-center gap-2"
              >
                <input
                  type="text"
                  value={domainInput}
                  onChange={(e) => setDomainInput(e.target.value)}
                  placeholder={t("antiAbuse.domainPlaceholder")}
                  className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="submit"
                  className="rounded-xl bg-slate-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
                >
                  {t("antiAbuse.addDomainButton")}
                </button>
              </form>
            </div>

            <div className="mt-4 grid gap-4 md:grid-cols-2">
              <div className="rounded-xl border border-border bg-slate-50 p-3">
                <p className="text-xs font-semibold text-slate-700">
                  {t("antiAbuse.customDomains")}
                </p>
                {domains && domains.customDomains.length > 0 ? (
                  <ul className="mt-2 flex flex-wrap gap-2">
                    {domains.customDomains.map((dom) => (
                      <li
                        key={dom}
                        className="inline-flex items-center gap-1.5 rounded-full bg-white px-2.5 py-1 text-xs font-medium text-slate-800 shadow-xs"
                      >
                        <span>{dom}</span>
                        <button
                          type="button"
                          aria-label={`Remove ${dom}`}
                          onClick={() => setPendingAction({ kind: "removeDomain", domain: dom })}
                          className="text-slate-400 hover:text-destructive"
                        >
                          <Trash2 className="h-3 w-3" />
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : (
                  <p className="mt-2 text-xs text-muted-foreground">
                    {t("antiAbuse.noCustomDomains")}
                  </p>
                )}
              </div>

              <div className="rounded-xl border border-border bg-slate-50 p-3">
                <p className="text-xs font-semibold text-slate-700">
                  {t("antiAbuse.builtinDomains")} ({domains?.builtinDomains.length ?? 0})
                </p>
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {domains?.builtinDomains.slice(0, 12).map((dom) => (
                    <span
                      key={dom}
                      className="rounded-full bg-slate-200/80 px-2 py-0.5 text-[11px] text-slate-700"
                    >
                      {dom}
                    </span>
                  ))}
                  {domains && domains.builtinDomains.length > 12 && (
                    <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-600">
                      +{domains.builtinDomains.length - 12}
                    </span>
                  )}
                </div>
              </div>
            </div>
          </section>

          <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">{t("antiAbuse.rateLimitsTitle")}</h2>
            {rateLimits.length === 0 ? (
              <p className="mt-2 text-xs text-muted-foreground">{t("antiAbuse.noRateLimits")}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4 font-semibold">IP</th>
                      <th className="py-2 pr-4 font-semibold">Attempts</th>
                      <th className="py-2 pr-4 font-semibold">TTL (s)</th>
                      <th className="py-2 text-right font-semibold">{t("hosts.table.actions")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {rateLimits.map((item) => (
                      <tr key={item.ip}>
                        <td className="py-2.5 pr-4 font-mono text-slate-900">{item.ip}</td>
                        <td className="py-2.5 pr-4">
                          {item.attempts} / {item.maxAttempts}
                        </td>
                        <td className="py-2.5 pr-4">{item.ttlSeconds}s</td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() => setPendingAction({ kind: "unblockIp", ip: item.ip })}
                            className="rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                          >
                            {t("antiAbuse.unblockIp")}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2">
                <ShieldAlert className="h-4 w-4 text-amber-600" />
                <h2 className="text-sm font-bold text-slate-900">
                  {t("antiAbuse.cooldownsTitle")}
                </h2>
              </div>
              <form
                onSubmit={(e) => {
                  e.preventDefault();
                  void loadCooldowns(cooldownEmail);
                }}
                className="flex items-center gap-2"
              >
                <input
                  type="email"
                  value={cooldownEmail}
                  onChange={(e) => setCooldownEmail(e.target.value)}
                  placeholder={t("antiAbuse.cooldownEmailPlaceholder")}
                  className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground focus:border-indigo-500 focus:outline-none"
                />
                <button
                  type="submit"
                  disabled={isCooldownLoading}
                  className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
                >
                  {t("antiAbuse.searchCooldown")}
                </button>
              </form>
            </div>

            {isCooldownLoading ? (
              <div className="mt-3 h-12 animate-pulse rounded-xl bg-slate-100" />
            ) : cooldowns.length === 0 ? (
              <p className="mt-3 text-xs text-muted-foreground">{t("antiAbuse.noCooldowns")}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4 font-semibold">Email Hash</th>
                      <th className="py-2 pr-4 font-semibold">Allowed At</th>
                      <th className="py-2 pr-4 font-semibold">Count</th>
                      <th className="py-2 text-right font-semibold">{t("hosts.table.actions")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {cooldowns.map((cd) => (
                      <tr key={cd.id}>
                        <td className="py-2.5 pr-4 font-mono text-[11px] text-slate-700">
                          {cd.emailHash.slice(0, 16)}…
                        </td>
                        <td className="py-2.5 pr-4">
                          {new Date(cd.reRegisterAllowedAt).toLocaleString()}
                        </td>
                        <td className="py-2.5 pr-4">{cd.deletionCount}</td>
                        <td className="py-2.5 text-right">
                          <button
                            type="button"
                            onClick={() =>
                              setPendingAction({ kind: "clearCooldown", recordId: cd.id })
                            }
                            className="rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                          >
                            {t("antiAbuse.clearCooldown")}
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>
        </>
      )}

      <AdminConfirmReasonModal
        isOpen={pendingAction !== null}
        title={modalTitle}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setPendingAction(null);
        }}
        onConfirm={handleConfirm}
      />
    </div>
  );
}
