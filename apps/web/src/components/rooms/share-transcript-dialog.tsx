"use client";

import React, { useCallback, useEffect, useState } from "react";
import { Check, Copy, Link2, Loader2, Lock, X } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import {
  type ShareExpiryDays,
  type ShareLinkItem,
  createShareLink,
  listShareLinks,
  revokeShareLink,
} from "@/lib/share-link-api";

interface ShareTranscriptDialogProps {
  roomId: string;
  canAllowDownload: boolean;
  onClose: () => void;
}

const EXPIRY_OPTIONS: ReadonlyArray<{ value: ShareExpiryDays; labelKey: "share.expiry1d" | "share.expiry7d" | "share.expiry30d" | "share.expiryTranscript" }> = [
  { value: 1, labelKey: "share.expiry1d" },
  { value: 7, labelKey: "share.expiry7d" },
  { value: 30, labelKey: "share.expiry30d" },
  { value: null, labelKey: "share.expiryTranscript" },
];

function serializeExpiry(value: ShareExpiryDays): string {
  return value === null ? "null" : String(value);
}

function parseExpiry(raw: string): ShareExpiryDays {
  if (raw === "1") return 1;
  if (raw === "30") return 30;
  if (raw === "null") return null;
  return 7;
}

/** Modal on SCR-05 allowing the Host to create, copy once, list, and revoke share links (FR-409). */
export function ShareTranscriptDialog({
  roomId,
  canAllowDownload,
  onClose,
}: ShareTranscriptDialogProps) {
  const t = useDomainTranslator(roomsMessages);
  const { locale } = useI18n();
  const dateLocale = locale === "en" ? "en-US" : "vi-VN";

  const [expiresInDays, setExpiresInDays] = useState<ShareExpiryDays>(7);
  const [includeSummary, setIncludeSummary] = useState(true);
  const [allowDownload, setAllowDownload] = useState(false);

  const [links, setLinks] = useState<ShareLinkItem[]>([]);
  const [isLoadingList, setIsLoadingList] = useState(true);
  const [isCreating, setIsCreating] = useState(false);
  const [revokingId, setRevokingId] = useState<string | null>(null);
  const [createdUrl, setCreatedUrl] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  const loadLinks = useCallback(async () => {
    setIsLoadingList(true);
    try {
      const res = await listShareLinks(roomId);
      setLinks(res.items);
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("share.listError")));
    } finally {
      setIsLoadingList(false);
    }
  }, [roomId, t]);

  useEffect(() => {
    void loadLinks();
  }, [loadLinks]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const handleCreate = async (event: React.FormEvent) => {
    event.preventDefault();
    setIsCreating(true);
    setErrorMessage(null);
    setCopied(false);
    try {
      const created = await createShareLink(roomId, {
        expiresInDays,
        includeSummary,
        allowDownload: canAllowDownload ? allowDownload : false,
      });
      setCreatedUrl(created.url);
      await loadLinks();
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("share.createError")));
    } finally {
      setIsCreating(false);
    }
  };

  const handleCopy = async () => {
    if (!createdUrl || typeof navigator === "undefined" || !navigator.clipboard) {
      return;
    }
    try {
      await navigator.clipboard.writeText(createdUrl);
      setCopied(true);
    } catch {
      // Clipboard write may be blocked by browser permissions
    }
  };

  const handleRevoke = async (linkId: string) => {
    setRevokingId(linkId);
    setErrorMessage(null);
    try {
      await revokeShareLink(roomId, linkId);
      const nowIso = new Date().toISOString();
      setLinks((prev) =>
        prev.map((item) => (item.id === linkId ? { ...item, revokedAt: nowIso } : item))
      );
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("share.revokeError")));
    } finally {
      setRevokingId(null);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("share.dialogTitle")}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
    >
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div>
            <h3 className="flex items-center gap-2 text-base font-bold text-foreground">
              <Link2 className="h-4 w-4 text-indigo-600" />
              <span>{t("share.dialogTitle")}</span>
            </h3>
            <p className="mt-1 text-xs text-muted-foreground">{t("share.dialogDesc")}</p>
          </div>
          <button
            type="button"
            aria-label={t("share.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleCreate} className="mt-4 space-y-3 rounded-xl border border-border bg-background p-4">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            <span className="font-semibold text-foreground">{t("share.expiryLabel")}</span>
            <select
              value={serializeExpiry(expiresInDays)}
              onChange={(e) => setExpiresInDays(parseExpiry(e.target.value))}
              className="h-9 rounded-lg border border-border bg-background px-2.5 text-xs font-medium text-foreground focus-visible:border-primary focus-visible:outline-none"
            >
              {EXPIRY_OPTIONS.map((opt) => (
                <option key={serializeExpiry(opt.value)} value={serializeExpiry(opt.value)}>
                  {t(opt.labelKey)}
                </option>
              ))}
            </select>
          </label>

          <label className="flex items-center gap-2 text-xs text-foreground">
            <input
              type="checkbox"
              checked={includeSummary}
              onChange={(e) => setIncludeSummary(e.target.checked)}
              className="h-4 w-4 rounded border-border"
            />
            <span>{t("share.includeSummary")}</span>
          </label>

          <div className="space-y-1">
            <label className="flex items-center gap-2 text-xs text-foreground">
              <input
                type="checkbox"
                checked={canAllowDownload ? allowDownload : false}
                disabled={!canAllowDownload}
                onChange={(e) => setAllowDownload(e.target.checked)}
                className="h-4 w-4 rounded border-border disabled:opacity-50"
              />
              <span className={!canAllowDownload ? "text-muted-foreground" : undefined}>
                {t("share.allowDownload")}
              </span>
              {!canAllowDownload && <Lock className="h-3.5 w-3.5 text-muted-foreground" />}
            </label>
            {!canAllowDownload && (
              <p className="pl-6 text-[11px] text-muted-foreground">
                {t("share.allowDownloadLocked")}
              </p>
            )}
          </div>

          <button
            type="submit"
            disabled={isCreating}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {isCreating && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{isCreating ? t("share.creating") : t("share.createButton")}</span>
          </button>
        </form>

        {createdUrl && (
          <div className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50/70 p-3 dark:border-emerald-900 dark:bg-emerald-950/30">
            <p className="text-[11px] font-semibold text-emerald-800 dark:text-emerald-300">
              {t("share.createdUrlLabel")}
            </p>
            <div className="mt-2 flex items-center gap-2">
              <input
                type="text"
                readOnly
                value={createdUrl}
                className="h-8 flex-1 rounded-lg border border-border bg-background px-2.5 font-mono text-xs text-foreground"
              />
              <button
                type="button"
                onClick={() => void handleCopy()}
                className="inline-flex h-8 items-center gap-1 rounded-lg border border-border bg-background px-2.5 text-xs font-semibold text-foreground hover:bg-muted"
              >
                {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
                <span>{copied ? t("share.copiedUrl") : t("share.copyUrl")}</span>
              </button>
            </div>
          </div>
        )}

        {errorMessage && (
          <p role="alert" className="mt-3 text-xs font-medium text-destructive">
            {errorMessage}
          </p>
        )}

        <section className="mt-5">
          <h4 className="text-xs font-bold uppercase tracking-wider text-muted-foreground">
            {t("share.listTitle")}
          </h4>

          {isLoadingList ? (
            <div className="mt-2 flex items-center gap-2 text-xs text-muted-foreground">
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              <span>{t("share.listLoading")}</span>
            </div>
          ) : links.length === 0 ? (
            <p className="mt-2 text-xs text-muted-foreground">{t("share.listEmpty")}</p>
          ) : (
            <ul className="mt-2 space-y-2">
              {links.map((item) => {
                const isRevoked = item.revokedAt !== null;
                const isExpired = !isRevoked && new Date(item.expiresAt).getTime() <= Date.now();
                const statusLabel = isRevoked
                  ? t("share.statusRevoked")
                  : isExpired
                    ? t("share.statusExpired")
                    : t("share.statusActive");
                return (
                  <li
                    key={item.id}
                    className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border bg-background p-3 text-xs"
                  >
                    <div className="space-y-0.5">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-semibold text-foreground">
                          {t("share.tokenHintPrefix")} ...{item.tokenHint}
                        </span>
                        <span
                          className={`rounded-full px-2 py-0.5 text-[10px] font-semibold ${
                            isRevoked || isExpired
                              ? "bg-muted text-muted-foreground"
                              : "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                          }`}
                        >
                          {statusLabel}
                        </span>
                      </div>
                      <p className="text-[11px] text-muted-foreground">
                        {t("share.accessCount", { count: item.accessCount })} ·{" "}
                        {item.lastAccessedAt
                          ? t("share.lastAccessed", {
                              time: new Date(item.lastAccessedAt).toLocaleString(dateLocale),
                            })
                          : t("share.neverAccessed")}
                      </p>
                      <p className="text-[11px] text-muted-foreground">
                        {t("share.expiresAt", {
                          time: new Date(item.expiresAt).toLocaleString(dateLocale),
                        })}
                      </p>
                    </div>
                    {!isRevoked && !isExpired && (
                      <button
                        type="button"
                        disabled={revokingId === item.id}
                        onClick={() => void handleRevoke(item.id)}
                        className="h-8 rounded-lg border border-destructive/40 px-2.5 text-xs font-semibold text-destructive hover:bg-destructive/10 disabled:opacity-60"
                      >
                        {t("share.revokeButton")}
                      </button>
                    )}
                  </li>
                );
              })}
            </ul>
          )}
        </section>
      </div>
    </div>
  );
}
