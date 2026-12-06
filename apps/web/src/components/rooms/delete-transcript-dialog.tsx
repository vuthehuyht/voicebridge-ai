"use client";

import React, { useEffect, useRef, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { deleteRoomTranscripts } from "@/lib/room-api";

interface DeleteTranscriptDialogProps {
  roomId: string;
  roomTitle: string;
  onClose: () => void;
  onDeleted: () => void;
}

/** Confirmation step before the irreversible FR-107 transcript deletion. */
export function DeleteTranscriptDialog({
  roomId,
  roomTitle,
  onClose,
  onDeleted,
}: DeleteTranscriptDialogProps) {
  const t = useDomainTranslator(roomsMessages);
  const [isDeleting, setIsDeleting] = useState(false);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  // Focus the safe choice first so Enter never deletes by accident.
  const cancelButtonRef = useRef<HTMLButtonElement | null>(null);

  useEffect(() => {
    cancelButtonRef.current?.focus();
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape" && !isDeleting) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isDeleting, onClose]);

  const handleConfirm = async () => {
    setIsDeleting(true);
    setErrorMessage(null);
    try {
      await deleteRoomTranscripts(roomId);
      onDeleted();
    } catch (error) {
      setErrorMessage(apiErrorMessage(error, t("transcript.deleteError")));
      setIsDeleting(false);
    }
  };

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label={t("transcript.deleteTitle")}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isDeleting) {
          onClose();
        }
      }}
      className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 p-4 backdrop-blur-sm"
    >
      <div className="w-full max-w-md rounded-2xl border border-border bg-card p-6 shadow-2xl">
        <h3 className="text-base font-bold text-foreground">{t("transcript.deleteTitle")}</h3>
        <p className="mt-2 text-xs leading-relaxed text-muted-foreground">
          {t("transcript.deleteDesc", { room: roomTitle })}
        </p>
        {errorMessage && (
          <p role="alert" className="mt-3 text-xs font-medium text-destructive">
            {errorMessage}
          </p>
        )}
        <div className="mt-5 flex justify-end gap-2">
          <button
            ref={cancelButtonRef}
            type="button"
            disabled={isDeleting}
            onClick={onClose}
            className="h-9 rounded-lg border border-border bg-background px-4 text-xs font-semibold text-foreground hover:bg-muted disabled:opacity-60"
          >
            {t("transcript.deleteCancel")}
          </button>
          <button
            type="button"
            disabled={isDeleting}
            onClick={() => void handleConfirm()}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg bg-destructive px-4 text-xs font-semibold text-white hover:opacity-90 disabled:opacity-60"
          >
            {isDeleting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            <span>{t("transcript.deleteConfirm")}</span>
          </button>
        </div>
      </div>
    </div>
  );
}
