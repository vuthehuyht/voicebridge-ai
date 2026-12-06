import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { renderHook } from "@testing-library/react";
import type { TranscriptStatus } from "@/lib/room-api";
import {
  MAX_PENDING_TRANSCRIPT_POLLS,
  PENDING_TRANSCRIPT_POLL_INTERVAL_MS,
  usePendingTranscriptPoll,
} from "./use-pending-transcript-poll";

describe("usePendingTranscriptPoll", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("refreshes every interval while PENDING and stops after the poll budget", () => {
    const refresh = vi.fn();
    renderHook(() => usePendingTranscriptPoll("PENDING", refresh));

    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS);
    expect(refresh).toHaveBeenCalledTimes(1);

    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS * (MAX_PENDING_TRANSCRIPT_POLLS + 5));
    expect(refresh).toHaveBeenCalledTimes(MAX_PENDING_TRANSCRIPT_POLLS);
  });

  it("stops polling once the status leaves PENDING and never polls other statuses", () => {
    const refresh = vi.fn();
    const { rerender } = renderHook(
      ({ status }: { status: TranscriptStatus }) => usePendingTranscriptPoll(status, refresh),
      { initialProps: { status: "PENDING" as TranscriptStatus } }
    );
    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS);
    expect(refresh).toHaveBeenCalledTimes(1);

    rerender({ status: "READY" });
    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS * 3);
    expect(refresh).toHaveBeenCalledTimes(1);
  });

  it("keeps one poll budget when the refresh callback identity changes", () => {
    const first = vi.fn();
    const second = vi.fn();
    const { rerender } = renderHook(
      ({ refresh }: { refresh: () => void }) => usePendingTranscriptPoll("PENDING", refresh),
      { initialProps: { refresh: first } }
    );
    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS);
    rerender({ refresh: second });
    vi.advanceTimersByTime(PENDING_TRANSCRIPT_POLL_INTERVAL_MS);

    expect(first).toHaveBeenCalledTimes(1);
    expect(second).toHaveBeenCalledTimes(1);
  });
});
