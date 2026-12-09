import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import {
  type RoomItem,
  deleteRoomTranscripts,
  generateRoomSummary,
  getAllRoomTranscriptsAfter,
  getRoom,
  getRoomAnalytics,
  getRoomSummary,
} from "@/lib/room-api";
import { getMe } from "@/lib/user-api";
import RoomHistoryPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/dashboard/rooms/rm_hist_1/history/",
}));
vi.mock("@/lib/room-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-api")>()),
  getRoom: vi.fn(),
  getAllRoomTranscriptsAfter: vi.fn(),
  deleteRoomTranscripts: vi.fn(),
  generateRoomSummary: vi.fn(),
  getRoomAnalytics: vi.fn(),
  getRoomSummary: vi.fn(),
}));
vi.mock("@/lib/user-api", () => ({ getMe: vi.fn() }));
vi.mock("@/lib/share-link-api", () => ({
  createShareLink: vi.fn(),
  listShareLinks: vi.fn().mockResolvedValue({ items: [] }),
  revokeShareLink: vi.fn(),
}));

const getRoomMock = vi.mocked(getRoom);
const loadSegmentsMock = vi.mocked(getAllRoomTranscriptsAfter);
const deleteMock = vi.mocked(deleteRoomTranscripts);
const generateSummaryMock = vi.mocked(generateRoomSummary);
const getSummaryMock = vi.mocked(getRoomSummary);
const getAnalyticsMock = vi.mocked(getRoomAnalytics);
const getMeMock = vi.mocked(getMe);

const ENDED_ROOM = {
  roomId: "rm_hist_1",
  roomCode: "849-201",
  title: "Tech Summit Keynote",
  status: "ENDED",
  sourceLang: "vi-VN",
  targetLangs: ["en-US"],
  allowListenerDownload: false,
  totalCreditsUsed: "678.00",
  totalDurationSec: 2710,
  transcriptStatus: "READY",
  summaryStatus: "NONE",
  endedAt: "2026-12-01T10:00:00Z",
} as RoomItem;

function mockLoaded(room: Partial<RoomItem> = {}) {
  getRoomMock.mockResolvedValue({ ...ENDED_ROOM, ...room });
  getMeMock.mockResolvedValue({
    entitlements: { exportFormats: ["txt", "md"], aiSummaryLevel: "SOURCE_ONLY" },
  } as Awaited<ReturnType<typeof getMe>>);
  loadSegmentsMock.mockResolvedValue([
    {
      segmentId: "s1",
      seqStart: 1,
      seqEnd: 2,
      isFinal: true,
      sourceLang: "vi-VN",
      sourceText: "Xin chào",
      targetLang: "en-US",
      translatedText: "Hello everyone",
      ttsAudioUrl: null,
      startTimeMs: 0,
      endTimeMs: null,
      ts: 0,
    },
  ]);
}

describe("RoomHistoryPage (/dashboard/rooms/[roomId]/history)", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("shows room meta, the full transcript and downloads with plan locks for a READY transcript", async () => {
    mockLoaded();
    render(<RoomHistoryPage />);

    expect(await screen.findByRole("heading", { name: "Tech Summit Keynote" })).toBeInTheDocument();
    expect(getRoomMock).toHaveBeenCalledWith("rm_hist_1");
    expect(screen.getByText("45:10")).toBeInTheDocument();
    expect(screen.getByText("Sẵn sàng")).toBeInTheDocument();
    expect(await screen.findByText("Hello everyone")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tải biên bản định dạng TXT" })).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getAllByLabelText("Gói hiện tại không có định dạng này")).toHaveLength(3)
    );
    // Subtitle downloads also offer the spoken source language (same-language captions).
    const subtitleSelect = screen.getByLabelText("Ngôn ngữ phụ đề (SRT/VTT)") as HTMLSelectElement;
    expect(Array.from(subtitleSelect.options, (o) => o.value)).toEqual(["en-US", "vi-VN"]);
    expect(screen.getByRole("link", { name: "Quay lại phòng" })).toHaveAttribute(
      "href",
      "/dashboard/rooms/rm_hist_1"
    );
  });

  it("deletes the transcript after confirmation and hides downloads and sentences", async () => {
    mockLoaded();
    deleteMock.mockResolvedValue(undefined);
    render(<RoomHistoryPage />);
    expect(await screen.findByText("Hello everyone")).toBeInTheDocument();
    getRoomMock.mockResolvedValue({ ...ENDED_ROOM, transcriptStatus: "DELETED" });

    fireEvent.click(screen.getByRole("button", { name: "Xoá biên bản" }));
    fireEvent.click(screen.getByRole("button", { name: "Xoá vĩnh viễn" }));

    expect(await screen.findByRole("status")).toHaveTextContent("Đã xoá biên bản.");
    expect(deleteMock).toHaveBeenCalledWith("rm_hist_1");
    expect(screen.getByText("Đã xoá")).toBeInTheDocument();
    expect(screen.queryByText("Hello everyone")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải biên bản định dạng TXT" })).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Xoá biên bản" })).not.toBeInTheDocument();
    // The room is re-read after deleting, which also drops any refresh started before it.
    await waitFor(() => expect(getRoomMock).toHaveBeenCalledTimes(2));
    expect(screen.getByText("Đã xoá")).toBeInTheDocument();
  });

  it("shows a failed refresh inline while keeping the loaded room", async () => {
    mockLoaded({ transcriptStatus: "PENDING" });
    render(<RoomHistoryPage />);
    expect(await screen.findByText(/Biên bản đang được lưu/)).toBeInTheDocument();

    getRoomMock.mockRejectedValue(new Error("network"));
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể tải thông tin phòng dịch.");
    expect(screen.getByRole("heading", { name: "Tech Summit Keynote" })).toBeInTheDocument();
  });

  it("shows the pending notice without downloads and re-reads the room on refresh", async () => {
    mockLoaded({ transcriptStatus: "PENDING" });
    render(<RoomHistoryPage />);

    expect(await screen.findByText(/Biên bản đang được lưu/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải biên bản định dạng TXT" })).not.toBeInTheDocument();
    // Sentences are still readable from the live log while the export runs.
    expect(await screen.findByText("Hello everyone")).toBeInTheDocument();

    getRoomMock.mockResolvedValue({ ...ENDED_ROOM });
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));

    expect(
      await screen.findByRole("button", { name: "Tải biên bản định dạng TXT" })
    ).toBeInTheDocument();
    expect(getRoomMock).toHaveBeenCalledTimes(2);
  });

  it("offers neither delete nor transcript when nothing was exported", async () => {
    mockLoaded({ transcriptStatus: "NONE", status: "ACTIVE", endedAt: null });
    render(<RoomHistoryPage />);

    expect(await screen.findByText("Biên bản được tạo sau khi phòng kết thúc.")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Xoá biên bản" })).not.toBeInTheDocument();
    expect(loadSegmentsMock).not.toHaveBeenCalled();
  });

  it("shows the API error with a way back when the room cannot be loaded", async () => {
    getRoomMock.mockRejectedValue(new ApiError(403, "FORBIDDEN", "Forbidden"));
    getMeMock.mockResolvedValue({} as Awaited<ReturnType<typeof getMe>>);
    render(<RoomHistoryPage />);

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Quay lại Dashboard" })).toHaveAttribute("href", "/dashboard");
  });

  it("switches to the AI summary tab and generates", async () => {
    mockLoaded();
    generateSummaryMock.mockResolvedValue({
      roomId: "rm_hist_1",
      generatedAt: "2026-12-08T10:00:00Z",
      modelId: "global.anthropic.claude-haiku-4-5-20251001-v1:0",
      creditsCharged: "15.00",
      summariesByLang: {
        "vi-VN": { overview: "Tóm tắt phiên họp.", keyTakeaways: [], actionItems: [] },
      },
      cached: false,
    });
    render(<RoomHistoryPage />);
    expect(await screen.findByRole("heading", { name: "Tech Summit Keynote" })).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Tóm tắt AI" }));
    fireEvent.click(await screen.findByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" }));

    expect(await screen.findByText("Tóm tắt phiên họp.")).toBeInTheDocument();
  });

  it("jumps from a takeaway back to the transcript tab", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    mockLoaded({ summaryStatus: "READY" });
    loadSegmentsMock.mockResolvedValue([
      {
        segmentId: "s0",
        seqStart: 1,
        seqEnd: 2,
        isFinal: true,
        sourceLang: "vi-VN",
        sourceText: "Mở đầu",
        targetLang: "en-US",
        translatedText: "Opening",
        ttsAudioUrl: null,
        startTimeMs: 0,
        endTimeMs: null,
        ts: 0,
      },
      {
        segmentId: "s1",
        seqStart: 3,
        seqEnd: 4,
        isFinal: true,
        sourceLang: "vi-VN",
        sourceText: "Ngân sách",
        targetLang: "en-US",
        translatedText: "Budget target",
        ttsAudioUrl: null,
        startTimeMs: 65_000,
        endTimeMs: null,
        ts: 0,
      },
    ]);
    getSummaryMock.mockResolvedValue({
      roomId: "rm_hist_1",
      generatedAt: "2026-12-08T10:00:00Z",
      modelId: "global.anthropic.claude-haiku-4-5-20251001-v1:0",
      creditsCharged: "15.00",
      summariesByLang: {
        "vi-VN": {
          overview: "Tóm tắt.",
          keyTakeaways: [{ timestamp: "01:05", topic: "Ngân sách", summary: "Chi tiết" }],
          actionItems: [],
        },
      },
      cached: true,
    });

    render(<RoomHistoryPage />);
    expect(await screen.findByText("Budget target")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Tóm tắt AI" }));
    fireEvent.click(await screen.findByRole("button", { name: /\[01:05\]/ }));

    expect(screen.getByRole("tab", { name: "Nội dung bản dịch" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    const focused = (await screen.findByText("Budget target")).closest("li");
    expect(focused).toHaveAttribute("data-focused", "true");
  });

  it("polls while the summary is PROCESSING", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      mockLoaded({ summaryStatus: "PROCESSING" });
      render(<RoomHistoryPage />);

      await screen.findByRole("heading", { name: "Tech Summit Keynote" });
      expect(getRoomMock).toHaveBeenCalledTimes(1);
      await act(async () => {
        await vi.advanceTimersByTimeAsync(5_000);
      });
      await waitFor(() => expect(getRoomMock).toHaveBeenCalledTimes(2));
    } finally {
      vi.useRealTimers();
    }
  });

  it("shows the share button when transcript is READY and hides it when DELETED", async () => {
    mockLoaded({ transcriptStatus: "READY" });
    render(<RoomHistoryPage />);
    const shareBtn = await screen.findByRole("button", { name: "Chia sẻ" });
    expect(shareBtn).toBeInTheDocument();
    fireEvent.click(shareBtn);
    expect(await screen.findByRole("dialog", { name: "Chia sẻ biên bản sau phiên" })).toBeInTheDocument();

    vi.clearAllMocks();
    cleanup();
    mockLoaded({ transcriptStatus: "DELETED" });
    render(<RoomHistoryPage />);
    expect(await screen.findByText("Đã xoá")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Chia sẻ" })).not.toBeInTheDocument();
  });

  it("renders the 3rd Analytics & Cost tab and loads session analytics", async () => {
    mockLoaded({ transcriptStatus: "READY" });
    getAnalyticsMock.mockResolvedValue({
      roomId: "rm_hist_1",
      roomCode: "849-201",
      roomTitle: "Tech Summit Keynote",
      status: "ENDED",
      sourceLang: "vi-VN",
      targetLangs: ["en-US"],
      startedAt: null,
      endedAt: null,
      totalDurationSec: 2710,
      peakListeners: 24,
      avgListeners: 14.2,
      analyticsLevel: "DETAILED_CSV",
      hasDetailedAnalytics: true,
      canExportCsv: true,
      canExportPdf: false,
      creditBreakdown: {
        sttCredits: "250.00",
        mtCredits: "120.00",
        ttsCredits: "200.00",
        listenerCredits: "108.00",
        totalCredits: "678.00",
        bucketBreakdown: { promo: "0.00", plan: "678.00", topup: "0.00" },
        totalAudioSeconds: "2710.00",
        totalListenerSeconds: 38482,
        totalTranslatedChars: 34000,
        totalTtsChars: 50000,
      },
      timeline: [],
      languageDistribution: [],
      intervals: [],
    });

    render(<RoomHistoryPage />);
    const analyticsTab = await screen.findByRole("tab", { name: "Phân tích & Chi phí" });
    fireEvent.click(analyticsTab);

    expect(analyticsTab).toHaveAttribute("aria-selected", "true");
    expect(await screen.findByText("24")).toBeInTheDocument();
    expect(getAnalyticsMock).toHaveBeenCalledWith("rm_hist_1");
  });
});
