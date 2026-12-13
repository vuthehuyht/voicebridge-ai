"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { RefreshCw, Search } from "lucide-react";
import { adminApiError } from "@/components/admin/admin-feedback";
import { HostAntiAbusePanel } from "@/components/admin/host-anti-abuse-panel";
import { listAdminHosts, type AdminHostListItem } from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { useLocalizedMessage } from "@/lib/i18n/use-localized-message";

type HostsTab = "directory" | "antiAbuse";

const PAGE_SIZE = 20;

export default function AdminHostsPage() {
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const requestIdRef = useRef(0);

  const [tab, setTab] = useState<HostsTab>("directory");
  const [searchInput, setSearchInput] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [planCode, setPlanCode] = useState("");
  const [statusFilter, setStatusFilter] = useState("");
  const [page, setPage] = useState(1);

  const [items, setItems] = useState<AdminHostListItem[]>([]);
  const [total, setTotal] = useState(0);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useLocalizedMessage();

  const loadHosts = useCallback(
    async (opts: { search: string; planCode: string; status: string; page: number }) => {
      const requestId = ++requestIdRef.current;
      setIsLoading(true);
      setErrorMsg(null);
      try {
        const res = await listAdminHosts({
          search: opts.search,
          planCode: opts.planCode,
          status: opts.status,
          page: opts.page,
          pageSize: PAGE_SIZE,
        });
        if (requestId !== requestIdRef.current) return;
        setItems(res.items);
        setTotal(res.total);
      } catch (error) {
        if (requestId !== requestIdRef.current) return;
        setErrorMsg(adminApiError(error, "hosts.loadError"));
      } finally {
        if (requestId === requestIdRef.current) {
          setIsLoading(false);
        }
      }
    },
    [setErrorMsg]
  );

  useEffect(() => {
    if (tab !== "directory") return;
    void loadHosts({
      search: appliedSearch,
      planCode,
      status: statusFilter,
      page,
    });
  }, [tab, appliedSearch, planCode, statusFilter, page, loadHosts]);

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div>
          <h1 className="text-xl font-bold text-slate-900">{t("hosts.title")}</h1>
          <p className="mt-1 text-xs text-muted-foreground">{t("hosts.subtitle")}</p>
        </div>

        <div className="inline-flex rounded-xl border border-border bg-slate-50 p-1">
          <button
            type="button"
            onClick={() => setTab("directory")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              tab === "directory"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {t("hosts.tabs.directory")}
          </button>
          <button
            type="button"
            onClick={() => setTab("antiAbuse")}
            className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-colors ${
              tab === "antiAbuse"
                ? "bg-white text-slate-900 shadow-xs"
                : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {t("hosts.tabs.antiAbuse")}
          </button>
        </div>
      </div>

      {tab === "antiAbuse" ? (
        <HostAntiAbusePanel />
      ) : (
        <>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              setPage(1);
              setAppliedSearch(searchInput);
            }}
            className="flex flex-wrap items-center gap-3 rounded-2xl border border-border bg-white p-4 shadow-xs"
          >
            <div className="relative flex-1 min-w-[220px]">
              <Search className="pointer-events-none absolute left-3 top-2.5 h-3.5 w-3.5 text-slate-400" />
              <input
                type="text"
                value={searchInput}
                onChange={(e) => setSearchInput(e.target.value)}
                placeholder={t("hosts.filters.searchPlaceholder")}
                className="w-full rounded-xl border border-border bg-white py-1.5 pl-8 pr-3 text-xs text-foreground focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <select
              aria-label="Plan filter"
              value={planCode}
              onChange={(e) => {
                setPage(1);
                setPlanCode(e.target.value);
              }}
              className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground focus:border-indigo-500 focus:outline-none"
            >
              <option value="">{t("hosts.filters.allPlans")}</option>
              <option value="FREE">FREE</option>
              <option value="PRO">PRO</option>
              <option value="BUSINESS">BUSINESS</option>
              <option value="ENTERPRISE">ENTERPRISE</option>
            </select>

            <select
              aria-label="Status filter"
              value={statusFilter}
              onChange={(e) => {
                setPage(1);
                setStatusFilter(e.target.value);
              }}
              className="rounded-xl border border-border bg-white px-3 py-1.5 text-xs text-foreground focus:border-indigo-500 focus:outline-none"
            >
              <option value="">{t("hosts.filters.allStatuses")}</option>
              <option value="ACTIVE">ACTIVE</option>
              <option value="SUSPENDED">SUSPENDED</option>
              <option value="DELETED">DELETED</option>
            </select>

            <button
              type="submit"
              className="rounded-xl bg-slate-900 px-4 py-1.5 text-xs font-semibold text-white hover:bg-slate-800"
            >
              {t("hosts.filters.searchButton")}
            </button>

            <button
              type="button"
              onClick={() =>
                void loadHosts({
                  search: appliedSearch,
                  planCode,
                  status: statusFilter,
                  page,
                })
              }
              disabled={isLoading}
              aria-label={tc("actions.retry")}
              className="inline-flex items-center gap-1.5 rounded-xl border border-border bg-white px-3 py-1.5 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isLoading ? "animate-spin" : ""}`} />
            </button>
          </form>

          {errorMsg && (
            <div
              role="alert"
              className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
            >
              <span>{errorMsg}</span>
              <button
                type="button"
                onClick={() =>
                  void loadHosts({
                    search: appliedSearch,
                    planCode,
                    status: statusFilter,
                    page,
                  })
                }
                className="rounded-lg bg-white px-3 py-1 font-semibold text-destructive shadow-xs"
              >
                {tc("actions.retry")}
              </button>
            </div>
          )}

          <div className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            {isLoading ? (
              <div className="animate-pulse space-y-3">
                <div className="h-10 rounded-xl bg-slate-100" />
                <div className="h-10 rounded-xl bg-slate-100" />
              </div>
            ) : items.length === 0 ? (
              <p className="py-6 text-center text-xs text-muted-foreground">
                {t("hosts.table.empty")}
              </p>
            ) : (
              <>
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-xs">
                    <thead className="border-b border-border text-muted-foreground">
                      <tr>
                        <th className="py-2 pr-4 font-semibold">{t("hosts.table.host")}</th>
                        <th className="py-2 pr-4 font-semibold">{t("hosts.table.plan")}</th>
                        <th className="py-2 pr-4 font-semibold">{t("hosts.table.status")}</th>
                        <th className="py-2 pr-4 font-semibold">{t("hosts.table.credits")}</th>
                        <th className="py-2 pr-4 font-semibold">{t("hosts.table.createdAt")}</th>
                        <th className="py-2 text-right font-semibold">{t("hosts.table.actions")}</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-border">
                      {items.map((host) => (
                        <tr key={host.id}>
                          <td className="py-3 pr-4">
                            <div className="font-semibold text-slate-900">
                              {host.fullName || host.email}
                            </div>
                            <div className="text-[11px] text-muted-foreground">{host.email}</div>
                          </td>
                          <td className="py-3 pr-4">
                            <span className="rounded-full bg-indigo-50 px-2.5 py-0.5 text-[11px] font-bold text-indigo-700">
                              {host.planCode ?? "—"}
                            </span>
                          </td>
                          <td className="py-3 pr-4">
                            <span
                              className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                                host.status === "ACTIVE"
                                  ? "bg-emerald-100 text-emerald-700"
                                  : host.status === "SUSPENDED"
                                    ? "bg-rose-100 text-rose-700"
                                    : "bg-slate-200 text-slate-700"
                              }`}
                            >
                              {host.status}
                            </span>
                          </td>
                          <td className="py-3 pr-4 font-semibold text-slate-900">
                            {host.totalCredits.toFixed(2)} Cr
                          </td>
                          <td className="py-3 pr-4 text-muted-foreground">
                            {new Date(host.createdAt).toLocaleDateString()}
                          </td>
                          <td className="py-3 text-right">
                            <Link
                              href={`/admin/hosts/${host.id}`}
                              className="inline-flex rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                            >
                              {t("hosts.table.inspect")}
                            </Link>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>

                <div className="mt-4 flex items-center justify-between border-t border-border pt-3 text-xs text-muted-foreground">
                  <span>
                    {t("hosts.pagination", {
                      page,
                      totalPages,
                      total,
                    })}
                  </span>
                  <div className="flex gap-2">
                    <button
                      type="button"
                      disabled={page <= 1}
                      onClick={() => setPage((p) => Math.max(1, p - 1))}
                      className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground hover:bg-muted disabled:opacity-50"
                    >
                      {t("hosts.prevPage")}
                    </button>
                    <button
                      type="button"
                      disabled={page >= totalPages}
                      onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
                      className="rounded-xl border border-border bg-white px-3 py-1 font-semibold text-foreground hover:bg-muted disabled:opacity-50"
                    >
                      {t("hosts.nextPage")}
                    </button>
                  </div>
                </div>
              </>
            )}
          </div>
        </>
      )}
    </div>
  );
}
