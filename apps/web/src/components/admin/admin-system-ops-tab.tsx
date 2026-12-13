"use client";

import React, { useEffect, useState } from "react";
import { adminApiError, adminText } from "@/components/admin/admin-feedback";
import { isValidAuditReason } from "@/components/admin/admin-modal-shell";
import {
  updateAdminKillswitch,
  updateAdminSystemBanner,
  type AdminKillswitchStateResponse,
  type AdminWorkerHealthResponse,
  type SystemBannerResponse,
} from "@/lib/admin-api";
import { adminMessages } from "@/lib/i18n/messages/admin";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { type LocalizedText, useLocalizedMessage } from "@/lib/i18n/use-localized-message";

const KILLSWITCH_PROVIDERS = ["aws_polly", "azure_speech"] as const;
const KILLSWITCH_LANGS = ["vi-VN", "th-TH", "id-ID", "en-US", "ja-JP"] as const;

function toLocalDatetimeInput(iso: string | null): string {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

interface AdminSystemOpsTabProps {
  workers: AdminWorkerHealthResponse | null;
  initialKillswitch: AdminKillswitchStateResponse | null;
  initialBanner: SystemBannerResponse | null;
  onSuccessFeedback: (msg: LocalizedText) => void;
}

export function AdminSystemOpsTab({
  workers,
  initialKillswitch,
  initialBanner,
  onSuccessFeedback,
}: AdminSystemOpsTabProps) {
  const t = useDomainTranslator(adminMessages);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const [killswitch, setKillswitch] = useState<AdminKillswitchStateResponse | null>(
    initialKillswitch
  );
  const [textOnlyGlobal, setTextOnlyGlobal] = useState(false);
  const [disabledProviders, setDisabledProviders] = useState<string[]>([]);
  const [disabledLanguages, setDisabledLanguages] = useState<string[]>([]);
  const [ksReason, setKsReason] = useState("");
  const [ksError, setKsError] = useLocalizedMessage();

  const [bannerEnabled, setBannerEnabled] = useState(false);
  const [bannerSeverity, setBannerSeverity] = useState<"info" | "warning" | "critical">("info");
  const [bannerVi, setBannerVi] = useState("");
  const [bannerEn, setBannerEn] = useState("");
  const [bannerExpires, setBannerExpires] = useState("");
  const [bannerReason, setBannerReason] = useState("");
  const [bannerError, setBannerError] = useLocalizedMessage();

  useEffect(() => {
    if (initialKillswitch) {
      setKillswitch(initialKillswitch);
      setTextOnlyGlobal(initialKillswitch.textOnlyGlobal);
      setDisabledProviders(initialKillswitch.disabledProviders);
      setDisabledLanguages(initialKillswitch.disabledLanguages);
    }
  }, [initialKillswitch]);

  useEffect(() => {
    if (initialBanner) {
      setBannerEnabled(initialBanner.enabled);
      setBannerSeverity(
        initialBanner.severity === "warning" || initialBanner.severity === "critical"
          ? initialBanner.severity
          : "info"
      );
      setBannerVi(initialBanner.messageVi);
      setBannerEn(initialBanner.messageEn);
      setBannerExpires(toLocalDatetimeInput(initialBanner.expiresAt));
    }
  }, [initialBanner]);

  const toggleListValue = (list: string[], value: string, setter: (next: string[]) => void) => {
    setter(list.includes(value) ? list.filter((x) => x !== value) : [...list, value]);
  };

  const handleSaveKillswitch = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    const cleanedReason = ksReason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setKsError(adminText("confirmModal.reasonErrorLength"));
      return;
    }
    setIsSubmitting(true);
    setKsError(null);
    try {
      const updated = await updateAdminKillswitch({
        textOnlyGlobal,
        disabledProviders,
        disabledLanguages,
        reason: cleanedReason,
      });
      setKillswitch(updated);
      setKsReason("");
      onSuccessFeedback(adminText("operations.saveSuccess"));
    } catch (error) {
      setKsError(adminApiError(error, "operations.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handleSaveBanner = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    if (isSubmitting) return;
    const cleanedReason = bannerReason.trim();
    if (!isValidAuditReason(cleanedReason)) {
      setBannerError(adminText("confirmModal.reasonErrorLength"));
      return;
    }
    let isoExpires: string | null = null;
    if (bannerExpires.trim()) {
      const parsed = new Date(bannerExpires);
      if (Number.isNaN(parsed.getTime())) {
        setBannerError(adminText("promos.formModal.invalidExpiry"));
        return;
      }
      isoExpires = parsed.toISOString();
    }
    setIsSubmitting(true);
    setBannerError(null);
    try {
      const saved = await updateAdminSystemBanner({
        enabled: bannerEnabled,
        severity: bannerSeverity,
        messageVi: bannerVi,
        messageEn: bannerEn,
        expiresAt: isoExpires,
        clearExpiresAt: !bannerExpires.trim(),
        reason: cleanedReason,
      });
      setBannerExpires(toLocalDatetimeInput(saved.expiresAt));
      setBannerReason("");
      onSuccessFeedback(adminText("operations.saveSuccess"));
    } catch (error) {
      setBannerError(adminApiError(error, "operations.loadError"));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-6">
      <section className="rounded-2xl border border-border bg-white p-5 shadow-xs">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-bold text-slate-900">{t("operations.workers.title")}</h2>
          {workers && !workers.redisOk && (
            <span
              role="status"
              className="rounded-full bg-rose-100 px-2.5 py-0.5 text-[11px] font-semibold text-rose-700"
            >
              {t("operations.workers.redisDegraded")}
            </span>
          )}
        </div>
        {workers && (
          <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <div className="text-[11px] text-muted-foreground">
                {t("operations.workers.failedExports")}
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {workers.failedTranscriptExports}
              </div>
            </div>
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <div className="text-[11px] text-muted-foreground">
                {t("operations.workers.pendingJournals")}
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {workers.pendingBillingJournals}
              </div>
            </div>
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <div className="text-[11px] text-muted-foreground">
                {t("operations.workers.inflightJournals")}
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {workers.inflightBillingJournals}
              </div>
            </div>
            <div className="rounded-xl border border-border bg-slate-50 p-3">
              <div className="text-[11px] text-muted-foreground">
                {t("operations.workers.activeRooms")}
              </div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {workers.activeRoomsCount}
              </div>
            </div>
          </div>
        )}
      </section>

      <form
        noValidate
        onSubmit={(e) => void handleSaveKillswitch(e)}
        className="space-y-4 rounded-2xl border border-border bg-white p-5 shadow-xs"
      >
        <h2 className="text-sm font-bold text-slate-900">{t("operations.killswitch.title")}</h2>

        {killswitch && Object.keys(killswitch.providerErrorCounts5xx).length > 0 && (
          <div className="flex flex-wrap gap-2 text-xs">
            {Object.entries(killswitch.providerErrorCounts5xx).map(([prov, cnt]) => (
              <span
                key={prov}
                className="rounded-full bg-rose-50 px-2.5 py-0.5 font-semibold text-rose-700"
              >
                {prov} 5xx: {cnt}
              </span>
            ))}
          </div>
        )}

        <label className="flex items-center gap-2 text-xs font-medium text-slate-800">
          <input
            type="checkbox"
            checked={textOnlyGlobal}
            onChange={(e) => setTextOnlyGlobal(e.target.checked)}
            className="rounded border-border"
          />
          <span>{t("operations.killswitch.textOnlyGlobal")}</span>
        </label>

        <div>
          <p className="text-xs font-semibold text-slate-700">
            {t("operations.killswitch.providersLabel")}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-3">
            {KILLSWITCH_PROVIDERS.map((prov) => (
              <label key={prov} className="flex items-center gap-1.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={disabledProviders.includes(prov)}
                  onChange={() => toggleListValue(disabledProviders, prov, setDisabledProviders)}
                />
                <span className="font-mono">{prov}</span>
              </label>
            ))}
          </div>
        </div>

        <div>
          <p className="text-xs font-semibold text-slate-700">
            {t("operations.killswitch.languagesLabel")}
          </p>
          <div className="mt-1.5 flex flex-wrap gap-3">
            {KILLSWITCH_LANGS.map((lang) => (
              <label key={lang} className="flex items-center gap-1.5 text-xs text-slate-700">
                <input
                  type="checkbox"
                  checked={disabledLanguages.includes(lang)}
                  onChange={() => toggleListValue(disabledLanguages, lang, setDisabledLanguages)}
                />
                <span className="font-mono">{lang}</span>
              </label>
            ))}
          </div>
        </div>

        <div>
          <label htmlFor="ks-reason" className="block text-xs font-semibold text-slate-700">
            {t("confirmModal.reasonLabel")}
          </label>
          <input
            id="ks-reason"
            type="text"
            value={ksReason}
            onChange={(e) => setKsReason(e.target.value)}
            placeholder={t("confirmModal.reasonPlaceholder")}
            className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
          />
        </div>

        {ksError && (
          <p role="alert" className="text-xs font-medium text-destructive">
            {ksError}
          </p>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {t("operations.killswitch.saveButton")}
          </button>
        </div>
      </form>

      <form
        noValidate
        onSubmit={(e) => void handleSaveBanner(e)}
        className="space-y-4 rounded-2xl border border-border bg-white p-5 shadow-xs"
      >
        <h2 className="text-sm font-bold text-slate-900">{t("operations.banner.title")}</h2>

        <div className="flex flex-wrap items-center gap-4">
          <label className="flex items-center gap-2 text-xs font-medium text-slate-800">
            <input
              type="checkbox"
              checked={bannerEnabled}
              onChange={(e) => setBannerEnabled(e.target.checked)}
            />
            <span>{t("operations.banner.enabledLabel")}</span>
          </label>

          <div className="flex items-center gap-2">
            <label htmlFor="banner-severity" className="text-xs font-semibold text-slate-700">
              {t("operations.banner.severityLabel")}
            </label>
            <select
              id="banner-severity"
              value={bannerSeverity}
              onChange={(e) => setBannerSeverity(e.target.value as "info" | "warning" | "critical")}
              className="rounded-xl border border-border bg-white px-3 py-1 text-xs"
            >
              <option value="info">info</option>
              <option value="warning">warning</option>
              <option value="critical">critical</option>
            </select>
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="banner-vi" className="block text-xs font-semibold text-slate-700">
              {t("operations.banner.messageViLabel")}
            </label>
            <input
              id="banner-vi"
              type="text"
              value={bannerVi}
              onChange={(e) => setBannerVi(e.target.value)}
              className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
            />
          </div>
          <div>
            <label htmlFor="banner-en" className="block text-xs font-semibold text-slate-700">
              {t("operations.banner.messageEnLabel")}
            </label>
            <input
              id="banner-en"
              type="text"
              value={bannerEn}
              onChange={(e) => setBannerEn(e.target.value)}
              className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
            />
          </div>
        </div>

        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label htmlFor="banner-expires" className="block text-xs font-semibold text-slate-700">
              {t("operations.banner.expiresAtLabel")}
            </label>
            <input
              id="banner-expires"
              type="datetime-local"
              value={bannerExpires}
              onChange={(e) => setBannerExpires(e.target.value)}
              className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
            />
          </div>
          <div>
            <label htmlFor="banner-reason" className="block text-xs font-semibold text-slate-700">
              {t("confirmModal.reasonLabel")}
            </label>
            <input
              id="banner-reason"
              type="text"
              value={bannerReason}
              onChange={(e) => setBannerReason(e.target.value)}
              placeholder={t("confirmModal.reasonPlaceholder")}
              className="mt-1 w-full rounded-xl border border-border px-3 py-1.5 text-xs"
            />
          </div>
        </div>

        {bannerError && (
          <p role="alert" className="text-xs font-medium text-destructive">
            {bannerError}
          </p>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className="rounded-xl bg-slate-900 px-4 py-2 text-xs font-semibold text-white hover:bg-slate-800 disabled:opacity-60"
          >
            {t("operations.banner.saveButton")}
          </button>
        </div>
      </form>
    </div>
  );
}
