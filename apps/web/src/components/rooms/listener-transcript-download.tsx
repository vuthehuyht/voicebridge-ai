"use client";

import React, { useCallback, useEffect, useState } from "react";
import { type RoomItem, getRoom, transcriptExportLanguages } from "@/lib/room-api";
import { TranscriptDownloadPanel } from "./transcript-download-panel";
import { TranscriptStatusNotice } from "./transcript-status-notice";
import { usePendingTranscriptPoll } from "./use-pending-transcript-poll";

interface ListenerTranscriptDownloadProps {
  roomId: string;
  ephemeralToken: string;
}

/**
 * Download entry point for a Listener once the room has ended (FR-406). Renders nothing unless
 * the Host enabled `allowListenerDownload`; the room is re-read while the export is PENDING so a
 * just-ended room turns READY without a page reload. FAILED/DELETED/NONE hints are written for
 * the Host (support, plan retention), so a Listener simply sees nothing in those states.
 */
export function ListenerTranscriptDownload({
  roomId,
  ephemeralToken,
}: ListenerTranscriptDownloadProps) {
  const [room, setRoom] = useState<RoomItem | null>(null);
  const [reloadNonce, setReloadNonce] = useState(0);
  const [isRefreshing, setIsRefreshing] = useState(false);

  useEffect(() => {
    let cancelled = false;
    setIsRefreshing(true);
    getRoom(roomId, ephemeralToken)
      .then((data) => {
        if (!cancelled) {
          setRoom(data);
        }
      })
      // An expired listener token or a deleted room simply hides the download entry point.
      .catch(() => undefined)
      .finally(() => {
        if (!cancelled) {
          setIsRefreshing(false);
        }
      });
    return () => {
      cancelled = true;
    };
  }, [roomId, ephemeralToken, reloadNonce]);

  const reloadRoom = useCallback(() => setReloadNonce((n) => n + 1), []);
  usePendingTranscriptPoll(room?.transcriptStatus === "PENDING", reloadRoom);

  if (!room?.allowListenerDownload) {
    return null;
  }

  if (room.transcriptStatus === "PENDING") {
    return (
      <TranscriptStatusNotice status="PENDING" onRefresh={reloadRoom} isRefreshing={isRefreshing} />
    );
  }

  if (room.transcriptStatus !== "READY") {
    return null;
  }

  return (
    <TranscriptDownloadPanel
      roomId={room.roomId}
      languages={transcriptExportLanguages(room)}
      ephemeralToken={ephemeralToken}
    />
  );
}
