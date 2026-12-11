"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import { AdminConfirmReasonModal } from "@/components/admin/admin-confirm-reason-modal";
import { useAdminSession } from "@/components/admin/admin-session-context";
import { HostRoomsTable } from "@/components/admin/host-rooms-table";
import { HostSubscriptionModal } from "@/components/admin/host-subscription-modal";
import { HostWalletAdjustModal } from "@/components/admin/host-wallet-adjust-modal";
import {
  adjustAdminHostWallet,
  assignAdminHostSubscription,
  getAdminHostDetail,
  retryAdminRoomExport,
  revokeAdminShareLink,
  updateAdminHostStatus,
  type AdminHostDetailResponse,
  type AdminWalletBucket,
} from "@/lib/admin-api";
import { apiErrorMessage } from "@/lib/api-base";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { pathSegmentAt } from "@/lib/route-segment";

type ConfirmModalAction =
  | { kind: "status"; nextStatus: "ACTIVE" | "SUSPENDED" }
  | { kind: "retryExport"; roomId: string }
  | { kind: "revokeLink"; linkId: string };

export default function AdminHostDetailPage() {
  const pathname = usePathname();
  const hostId = pathSegmentAt(pathname, 2);
  const adminSession = useAdminSession();
  const t = useDomainTranslator(adminMessages);
  const tc = useDomainTranslator(commonMessages);
  const tRef = useRef(t);
  tRef.current = t;
  const requestIdRef = useRef(0);

  const [detail, setDetail] = useState<AdminHostDetailResponse | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [modalError, setModalError] = useState<string | null>(null);
  const [feedbackMsg, setFeedbackMsg] = useState<string | null>(null);

  const [confirmAction, setConfirmAction] = useState<ConfirmModalAction | null>(null);
  const [isSubModalOpen, setIsSubModalOpen] = useState(false);
  const [isWalletModalOpen, setIsWalletModalOpen] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const loadDetail = useCallback(async (id: string) => {
    if (!id) {
      setIsLoading(false);
      return;
    }
    const requestId = ++requestIdRef.current;
    setIsLoading(true);
    setErrorMsg(null);
    try {
      const res = await getAdminHostDetail(id);
      if (requestId !== requestIdRef.current) return;
      setDetail(res);
    } catch (error) {
      if (requestId !== requestIdRef.current) return;
      setErrorMsg(apiErrorMessage(error, tRef.current("hostDetail.loadError")));
    } finally {
      if (requestId === requestIdRef.current) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    void loadDetail(hostId);
  }, [hostId, loadDetail]);

  const handleConfirmReasonAction = async (reason: string) => {
    if (!confirmAction || isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      if (confirmAction.kind === "status") {
        await updateAdminHostStatus(hostId, { status: confirmAction.nextStatus, reason });
        setFeedbackMsg(t("hostDetail.statusUpdated"));
      } else if (confirmAction.kind === "retryExport") {
        await retryAdminRoomExport(confirmAction.roomId, reason);
        setFeedbackMsg(t("hostDetail.retryExportSuccess"));
      } else {
        await revokeAdminShareLink(confirmAction.linkId, reason);
        setFeedbackMsg(t("hostDetail.revokeShareLinkSuccess"));
      }
      setConfirmAction(null);
      await loadDetail(hostId);
    } catch (error) {
      setModalError(apiErrorMessage(error, t("hostDetail.loadError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAssignSub = async (payload: {
    planCode: string;
    durationDays: number;
    grantMonthlyCredits: boolean;
    reason: string;
  }) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      await assignAdminHostSubscription(hostId, payload);
      setIsSubModalOpen(false);
      setFeedbackMsg(t("hostDetail.subModal.success"));
      await loadDetail(hostId);
    } catch (error) {
      setModalError(apiErrorMessage(error, t("hostDetail.loadError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleAdjustWallet = async (payload: {
    bucket: AdminWalletBucket;
    creditsDelta: number;
    expiresDays?: number;
    reason: string;
  }) => {
    if (isSubmitting) return;
    setIsSubmitting(true);
    setModalError(null);
    setFeedbackMsg(null);
    try {
      await adjustAdminHostWallet(hostId, payload);
      setIsWalletModalOpen(false);
      setFeedbackMsg(t("hostDetail.walletModal.success"));
      await loadDetail(hostId);
    } catch (error) {
      setModalError(apiErrorMessage(error, t("hostDetail.loadError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  const confirmModalTitle = (() => {
    if (!confirmAction) return "";
    if (confirmAction.kind === "status") {
      return confirmAction.nextStatus === "SUSPENDED"
        ? t("hostDetail.suspendTitle")
        : t("hostDetail.activateTitle");
    }
    if (confirmAction.kind === "retryExport") return t("hostDetail.retryExportTitle");
    return t("hostDetail.revokeShareLinkTitle");
  })();

  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-4">
        <Link
          href="/admin/hosts"
          className="inline-flex items-center gap-1.5 text-xs font-semibold text-slate-600 hover:text-slate-900"
        >
          <ArrowLeft className="h-3.5 w-3.5" />
          <span>{t("hostDetail.backToList")}</span>
        </Link>
      </div>

      {errorMsg && (
        <div
          role="alert"
          className="flex items-center justify-between gap-4 rounded-2xl border border-destructive/30 bg-destructive/10 px-4 py-3 text-xs text-destructive"
        >
          <span>{errorMsg}</span>
          <button
            type="button"
            onClick={() => void loadDetail(hostId)}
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

      {isLoading || !detail ? (
        <div className="animate-pulse rounded-2xl border border-border bg-white p-6">
          <div className="h-28 rounded-xl bg-slate-100" />
        </div>
      ) : (
        <>
          <section className="flex flex-wrap items-center justify-between gap-4 rounded-2xl border border-border bg-white p-5 shadow-xs">
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-xl font-bold text-slate-900">
                  {detail.profile?.fullName || detail.email}
                </h1>
                <span
                  className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                    detail.status === "ACTIVE"
                      ? "bg-emerald-100 text-emerald-700"
                      : detail.status === "SUSPENDED"
                        ? "bg-rose-100 text-rose-700"
                        : "bg-slate-200 text-slate-700"
                  }`}
                >
                  {detail.status}
                </span>
              </div>
              <p className="mt-1 text-xs text-muted-foreground">
                {detail.email} · <span className="font-mono">{detail.id}</span>
              </p>
            </div>

            {detail.status !== "DELETED" && detail.id !== adminSession?.adminUser.id && (
              <button
                type="button"
                onClick={() => {
                  setModalError(null);
                  setConfirmAction({
                    kind: "status",
                    nextStatus: detail.status === "ACTIVE" ? "SUSPENDED" : "ACTIVE",
                  });
                }}
                className={
                  detail.status === "ACTIVE"
                    ? "rounded-xl bg-rose-600 px-4 py-2 text-xs font-semibold text-white hover:bg-rose-700"
                    : "rounded-xl bg-emerald-600 px-4 py-2 text-xs font-semibold text-white hover:bg-emerald-700"
                }
              >
                {detail.status === "ACTIVE"
                  ? t("hostDetail.suspendAction")
                  : t("hostDetail.activateAction")}
              </button>
            )}
          </section>

          <div className="grid gap-6 lg:grid-cols-3">
            <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <h2 className="text-sm font-bold text-slate-900">{t("hostDetail.profileTitle")}</h2>
              <dl className="mt-3 space-y-2 text-xs">
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.fullName")}</dt>
                  <dd className="font-medium text-slate-900">{detail.profile?.fullName ?? "—"}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.phone")}</dt>
                  <dd className="font-medium text-slate-900">
                    {detail.profile?.phoneNumber ?? "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.timezone")}</dt>
                  <dd className="font-medium text-slate-900">{detail.profile?.timezone ?? "—"}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.company")}</dt>
                  <dd className="font-medium text-slate-900">
                    {detail.profile?.companyName ?? "—"}
                  </dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.taxCode")}</dt>
                  <dd className="font-medium text-slate-900">{detail.profile?.taxCode ?? "—"}</dd>
                </div>
                <div className="flex justify-between gap-2">
                  <dt className="text-muted-foreground">{t("hostDetail.address")}</dt>
                  <dd className="font-medium text-slate-900 text-right">
                    {detail.profile?.companyAddress ?? "—"}
                  </dd>
                </div>
              </dl>
            </section>

            <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-900">
                  {t("hostDetail.subscriptionTitle")}
                </h2>
                {detail.status !== "DELETED" && (
                  <button
                    type="button"
                    onClick={() => {
                      setModalError(null);
                      setIsSubModalOpen(true);
                    }}
                    className="rounded-xl border border-border bg-white px-3 py-1 text-xs font-semibold text-foreground hover:bg-muted"
                  >
                    {t("hostDetail.assignPlanAction")}
                  </button>
                )}
              </div>
              {detail.subscription ? (
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.planName")}</dt>
                    <dd className="font-bold text-indigo-700">{detail.subscription.planCode}</dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.provider")}</dt>
                    <dd className="font-medium text-slate-900">
                      {detail.subscription.paymentProvider}
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.periodEnd")}</dt>
                    <dd className="font-medium text-slate-900">
                      {detail.subscription.currentPeriodEnd
                        ? new Date(detail.subscription.currentPeriodEnd).toLocaleDateString()
                        : "—"}
                    </dd>
                  </div>
                </dl>
              ) : (
                <p className="mt-3 text-xs text-muted-foreground">
                  {t("hostDetail.noSubscription")}
                </p>
              )}
            </section>

            <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
              <div className="flex items-center justify-between gap-2">
                <h2 className="text-sm font-bold text-slate-900">{t("hostDetail.walletTitle")}</h2>
                {detail.status !== "DELETED" && (
                  <button
                    type="button"
                    onClick={() => {
                      setModalError(null);
                      setIsWalletModalOpen(true);
                    }}
                    className="rounded-xl bg-slate-900 px-3 py-1 text-xs font-semibold text-white hover:bg-slate-800"
                  >
                    {t("hostDetail.adjustWalletAction")}
                  </button>
                )}
              </div>
              {detail.wallet && (
                <dl className="mt-3 space-y-2 text-xs">
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.promoBucket")}</dt>
                    <dd className="font-semibold text-slate-900">
                      {detail.wallet.promoCredits.toFixed(2)} Cr
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.planBucket")}</dt>
                    <dd className="font-semibold text-slate-900">
                      {detail.wallet.planCredits.toFixed(2)} Cr
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2">
                    <dt className="text-muted-foreground">{t("hostDetail.topupBucket")}</dt>
                    <dd className="font-semibold text-slate-900">
                      {detail.wallet.topupCredits.toFixed(2)} Cr
                    </dd>
                  </div>
                  <div className="flex justify-between gap-2 border-t border-border pt-2">
                    <dt className="font-bold text-slate-900">{t("hostDetail.totalCredits")}</dt>
                    <dd className="font-bold text-indigo-700">
                      {detail.wallet.totalCredits.toFixed(2)} Cr
                    </dd>
                  </div>
                </dl>
              )}
            </section>
          </div>

          <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
            <h2 className="text-sm font-bold text-slate-900">
              {t("hostDetail.transactionsTitle")}
            </h2>
            {detail.recentTransactions.length === 0 ? (
              <p className="mt-2 text-xs text-muted-foreground">{t("hostDetail.noTransactions")}</p>
            ) : (
              <div className="mt-3 overflow-x-auto">
                <table className="w-full text-left text-xs">
                  <thead className="border-b border-border text-muted-foreground">
                    <tr>
                      <th className="py-2 pr-4 font-semibold">TX ID</th>
                      <th className="py-2 pr-4 font-semibold">Provider / Type</th>
                      <th className="py-2 pr-4 font-semibold">Amount</th>
                      <th className="py-2 pr-4 font-semibold">Credits</th>
                      <th className="py-2 font-semibold">Status</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border">
                    {detail.recentTransactions.map((tx) => (
                      <tr key={tx.id}>
                        <td className="py-2 pr-4 font-mono text-[11px]">{tx.transactionId}</td>
                        <td className="py-2 pr-4">
                          {tx.provider} · {tx.type}
                        </td>
                        <td className="py-2 pr-4">${tx.amount.toFixed(2)}</td>
                        <td className="py-2 pr-4">
                          {(tx.creditsGranted + tx.bonusCredits).toFixed(2)} Cr
                        </td>
                        <td className="py-2">{tx.status}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <HostRoomsTable
            rooms={detail.recentRooms}
            onRetryExport={(roomId) => {
              setModalError(null);
              setConfirmAction({ kind: "retryExport", roomId });
            }}
            onRevokeShareLink={(linkId) => {
              setModalError(null);
              setConfirmAction({ kind: "revokeLink", linkId });
            }}
          />
        </>
      )}

      <AdminConfirmReasonModal
        isOpen={confirmAction !== null}
        title={confirmModalTitle}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setConfirmAction(null);
        }}
        onConfirm={handleConfirmReasonAction}
      />

      <HostSubscriptionModal
        isOpen={isSubModalOpen}
        currentPlanCode={detail?.subscription?.planCode ?? "ENTERPRISE"}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setIsSubModalOpen(false);
        }}
        onConfirm={handleAssignSub}
      />

      <HostWalletAdjustModal
        isOpen={isWalletModalOpen}
        serverError={modalError}
        isSubmitting={isSubmitting}
        onClose={() => {
          setModalError(null);
          setIsWalletModalOpen(false);
        }}
        onConfirm={handleAdjustWallet}
      />
    </div>
  );
}
