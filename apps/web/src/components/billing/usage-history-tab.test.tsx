import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import {
  type SessionBreakdownResponse,
  type UsageHistoryItem,
  getSessionBreakdown,
  listUsageHistory,
} from "@/lib/wallet-api";
import { UsageHistoryTab } from "./usage-history-tab";
import type { LocalizedText } from "./billing-feedback";

vi.mock("@/lib/wallet-api", () => ({
  downloadSessionBreakdownCsv: vi.fn(),
  getSessionBreakdown: vi.fn(),
  listUsageHistory: vi.fn(),
}));

function makeEntry(overrides: Partial<UsageHistoryItem>): UsageHistoryItem {
  return {
    id: "entry-1",
    eventType: "ROOM_USAGE",
    referenceId: "room-1",
    description: "Room usage",
    creditsDelta: "-20.00",
    bucketBreakdown: {},
    balanceAfter: "980.00",
    createdAt: "2026-11-20T08:30:00Z",
    ...overrides,
  };
}

function makeFeedback() {
  const errorText = vi.fn<(message: string) => void>();
  const statusText = vi.fn<(message: string) => void>();
  // Components hand over locale-aware text; record what the default vi locale displays.
  return {
    showError: (message: LocalizedText) => errorText(message("vi")),
    showStatus: (message: LocalizedText) => statusText(message("vi")),
    clear: vi.fn(),
    clearError: vi.fn(),
    errorText,
    statusText,
  };
}

describe("UsageHistoryTab", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("offers reconciliation only for ROOM_USAGE rows with a room reference", async () => {
    vi.mocked(listUsageHistory).mockResolvedValue({
      items: [
        makeEntry({}),
        makeEntry({ id: "entry-2", eventType: "GRANT_PROMO", creditsDelta: "500.00" }),
        makeEntry({ id: "entry-3", referenceId: null }),
      ],
      total: 3,
      page: 1,
      limit: 25,
    });
    render(<UsageHistoryTab reloadNonce={0} feedback={makeFeedback()} />);

    expect(await screen.findAllByRole("button", { name: "Đối soát" })).toHaveLength(1);
  });

  it("opens the session breakdown modal and closes it again", async () => {
    vi.mocked(listUsageHistory).mockResolvedValue({
      items: [makeEntry({})],
      total: 1,
      page: 1,
      limit: 25,
    });
    vi.mocked(getSessionBreakdown).mockResolvedValue({
      roomId: "room-1",
      roomTitle: "Weekly sync",
      sttCredits: "1",
      mtCredits: "1",
      ttsCredits: "1",
      listenerCredits: "1",
      totalCredits: "4",
      intervals: [],
    } as unknown as SessionBreakdownResponse);
    const feedback = makeFeedback();
    render(<UsageHistoryTab reloadNonce={0} feedback={feedback} />);

    fireEvent.click(await screen.findByRole("button", { name: "Đối soát" }));

    expect(await screen.findByRole("dialog", { name: "Bảng kê đối soát phiên dịch" })).toBeVisible();
    expect(getSessionBreakdown).toHaveBeenCalledWith("room-1");
    expect(feedback.clearError).toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Đóng bảng kê" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  });

  it("refetches with the selected event filter", async () => {
    vi.mocked(listUsageHistory).mockResolvedValue({ items: [], total: 0, page: 1, limit: 25 });
    render(<UsageHistoryTab reloadNonce={0} feedback={makeFeedback()} />);

    await screen.findByText("Chưa có biến động Credit nào.");
    fireEvent.change(screen.getByRole("combobox", { name: "Lọc sự kiện sổ cái" }), {
      target: { value: "AI_SUMMARY" },
    });

    await waitFor(() =>
      expect(listUsageHistory).toHaveBeenLastCalledWith({
        eventType: "AI_SUMMARY",
        page: 1,
        limit: 25,
      })
    );
  });
});
