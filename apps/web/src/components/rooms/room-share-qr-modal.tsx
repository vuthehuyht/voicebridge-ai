"use client";

import React, { useEffect, useRef, useState } from "react";
import { Check, Copy, Download, Loader2, QrCode, X } from "lucide-react";
import { getCurrentLocale } from "@/lib/i18n/locale-store";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { fetchRoomQrBlob } from "@/lib/room-api";

export interface RoomShareQrModalProps {
  isOpen: boolean;
  roomId: string;
  roomCode: string;
  roomTitle: string;
  joinUrl: string;
  hasPasscode?: boolean;
  onClose: () => void;
}

export function RoomShareQrModal({
  isOpen,
  roomId,
  roomCode,
  roomTitle,
  joinUrl,
  hasPasscode = false,
  onClose,
}: RoomShareQrModalProps) {
  const t = useDomainTranslator(roomsMessages);
  const [qrObjectUrl, setQrObjectUrl] = useState<string | null>(null);
  const [isLoadingQr, setIsLoadingQr] = useState(false);
  const [qrError, setQrError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const [isDownloadingPng, setIsDownloadingPng] = useState(false);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onCloseRef.current();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isOpen]);

  useEffect(() => {
    if (!isOpen) {
      return;
    }
    let cancelled = false;
    let createdUrl: string | null = null;

    const loadQr = async () => {
      setIsLoadingQr(true);
      setQrError(null);
      try {
        const blob = await fetchRoomQrBlob(roomId, "svg");
        if (cancelled) {
          return;
        }
        createdUrl = URL.createObjectURL(blob);
        setQrObjectUrl(createdUrl);
      } catch {
        if (!cancelled) {
          setQrError(translateFromDictionary(roomsMessages, getCurrentLocale(), "qr.loadError"));
        }
      } finally {
        if (!cancelled) {
          setIsLoadingQr(false);
        }
      }
    };

    void loadQr();
    return () => {
      cancelled = true;
      if (createdUrl) {
        URL.revokeObjectURL(createdUrl);
      }
    };
  }, [isOpen, roomId]);

  if (!isOpen) {
    return null;
  }

  const handleCopyUrl = async () => {
    try {
      await navigator.clipboard.writeText(joinUrl);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 2000);
    } catch {
      setCopied(false);
    }
  };

  const handleDownloadPng = async () => {
    setIsDownloadingPng(true);
    setQrError(null);
    try {
      const pngBlob = await fetchRoomQrBlob(roomId, "png");
      const url = URL.createObjectURL(pngBlob);
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.download = `room-${roomCode}.png`;
      document.body.appendChild(anchor);
      anchor.click();
      anchor.remove();
      URL.revokeObjectURL(url);
    } catch {
      setQrError(t("qr.downloadError"));
    } finally {
      setIsDownloadingPng(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="room-qr-modal-title"
      onClick={(event) => {
        if (event.target === event.currentTarget) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-950/60 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
              <QrCode className="h-4 w-4" />
            </div>
            <div>
              <h3 id="room-qr-modal-title" className="text-base font-bold text-foreground">
                {t("qr.title")}
              </h3>
              <p className="text-xs text-muted-foreground">{roomTitle}</p>
            </div>
          </div>
          <button
            type="button"
            aria-label={t("qr.closeAria")}
            onClick={onClose}
            className="rounded-lg p-1 text-muted-foreground hover:bg-muted hover:text-foreground"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <div className="mt-5 flex flex-col items-center rounded-2xl border border-border bg-muted/30 p-5">
          {isLoadingQr ? (
            <div className="flex h-48 w-48 items-center justify-center">
              <Loader2 className="h-6 w-6 animate-spin text-indigo-600" />
            </div>
          ) : qrObjectUrl ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={qrObjectUrl}
              alt={t("qr.imgAlt", { roomCode })}
              className="h-48 w-48 rounded-xl bg-white p-2 shadow-sm"
            />
          ) : (
            <div className="flex h-48 w-48 items-center justify-center rounded-xl bg-white p-4 text-center text-xs text-muted-foreground">
              {qrError ?? t("qr.unavailable")}
            </div>
          )}

          <p className="mt-3 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
            {t("qr.joinCodeHeading")}
          </p>
          <p className="mt-0.5 font-mono text-2xl font-extrabold tracking-widest text-indigo-600">
            {roomCode}
          </p>
          {hasPasscode && (
            <p className="mt-1 text-[11px] font-medium text-amber-700">
              {t("qr.passcodeHint")}
            </p>
          )}
        </div>

        <div className="mt-4 space-y-2">
          <label htmlFor="room-share-join-url" className="block text-xs font-semibold text-foreground">
            {t("qr.joinUrlLabel")}
          </label>
          <div className="flex gap-2">
            <input
              id="room-share-join-url"
              type="text"
              readOnly
              value={joinUrl}
              className="h-9 flex-1 rounded-lg border border-border bg-background px-3 font-mono text-xs text-foreground"
            />
            <button
              type="button"
              onClick={() => void handleCopyUrl()}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-background px-3 text-xs font-semibold text-foreground hover:bg-muted"
            >
              {copied ? <Check className="h-3.5 w-3.5 text-emerald-600" /> : <Copy className="h-3.5 w-3.5" />}
              <span>{copied ? t("qr.copied") : t("qr.copy")}</span>
            </button>
          </div>
        </div>

        <div className="mt-5 flex items-center justify-end gap-2">
          <button
            type="button"
            disabled={isDownloadingPng}
            onClick={() => void handleDownloadPng()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg border border-border bg-background px-4 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            {isDownloadingPng ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Download className="h-3.5 w-3.5" />
            )}
            <span>{t("qr.downloadPng")}</span>
          </button>
          <button
            type="button"
            onClick={onClose}
            className="h-9 rounded-lg bg-indigo-600 px-4 text-xs font-semibold text-white hover:bg-indigo-700"
          >
            {t("qr.done")}
          </button>
        </div>
      </div>
    </div>
  );
}
