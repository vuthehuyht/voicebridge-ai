import { useEffect, useRef } from "react";
import type { TranscriptStatus } from "@/lib/room-api";

export const PENDING_TRANSCRIPT_POLL_INTERVAL_MS = 5_000;
/** About two minutes; an export still running after that is left to the manual refresh. */
export const MAX_PENDING_TRANSCRIPT_POLLS = 24;

/**
 * Re-reads the room on a bounded timer while its transcript export is PENDING, so a room that
 * just ended turns READY on screen without the user having to click "Check again".
 */
export function usePendingTranscriptPoll(
  status: TranscriptStatus | undefined,
  refresh: () => void
): void {
  // Read through a ref so a new callback identity does not restart the poll budget.
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  useEffect(() => {
    if (status !== "PENDING") {
      return;
    }
    let polls = 0;
    const timerId = window.setInterval(() => {
      polls += 1;
      if (polls > MAX_PENDING_TRANSCRIPT_POLLS) {
        window.clearInterval(timerId);
        return;
      }
      refreshRef.current();
    }, PENDING_TRANSCRIPT_POLL_INTERVAL_MS);
    return () => window.clearInterval(timerId);
  }, [status]);
}
