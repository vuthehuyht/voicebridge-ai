import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type RoomTranscriptSegment, getAllRoomTranscriptsAfter } from "@/lib/room-api";
import { TranscriptHistoryFeed } from "./transcript-history-feed";

vi.mock("@/lib/room-api", () => ({ getAllRoomTranscriptsAfter: vi.fn() }));

const loadMock = vi.mocked(getAllRoomTranscriptsAfter);

function segment(id: string, source: string, translated: string, startTimeMs: number): RoomTranscriptSegment {
  return {
    segmentId: id,
    seqStart: 1,
    seqEnd: 2,
    isFinal: true,
    sourceLang: "vi-VN",
    sourceText: source,
    targetLang: "en-US",
    translatedText: translated,
    ttsAudioUrl: null,
    startTimeMs,
    endTimeMs: null,
    ts: 0,
  };
}

describe("TranscriptHistoryFeed", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("lists final sentences with session times and filters them by search", async () => {
    loadMock.mockResolvedValue([
      segment("s1", "Xin chào", "Hello everyone", 1000),
      segment("s2", "Ngân sách quý", "Quarterly budget", 65_000),
      { ...segment("s3", "Đang nói", "Speaking", 70_000), isFinal: false },
    ]);
    render(<TranscriptHistoryFeed roomId="rm_1" languages={["en-US"]} />);

    expect(await screen.findByText("Hello everyone")).toBeInTheDocument();
    expect(screen.getByText("01:05")).toBeInTheDocument();
    expect(screen.queryByText("Speaking")).not.toBeInTheDocument();
    expect(loadMock).toHaveBeenCalledWith("rm_1", { lang: "en-US", afterSeq: 0 });

    fireEvent.change(screen.getByLabelText("Tìm kiếm trong biên bản"), { target: { value: "BUDGET" } });
    expect(screen.queryByText("Hello everyone")).not.toBeInTheDocument();
    expect(screen.getByText("Quarterly budget")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Tìm kiếm trong biên bản"), { target: { value: "zzz" } });
    expect(screen.getByText("Không có câu nào khớp với từ khoá.")).toBeInTheDocument();
  });

  it("reloads the transcript when the language changes", async () => {
    loadMock.mockResolvedValue([]);
    render(<TranscriptHistoryFeed roomId="rm_1" languages={["en-US", "ja-JP"]} />);
    expect(await screen.findByText("Biên bản chưa có câu nào.")).toBeInTheDocument();

    fireEvent.change(screen.getByLabelText("Ngôn ngữ"), { target: { value: "ja-JP" } });

    await waitFor(() =>
      expect(loadMock).toHaveBeenLastCalledWith("rm_1", { lang: "ja-JP", afterSeq: 0 })
    );
  });

  it("shows an error when the transcript cannot be loaded", async () => {
    loadMock.mockRejectedValue(new Error("network"));
    render(<TranscriptHistoryFeed roomId="rm_1" languages={["en-US"]} />);
    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể tải biên bản.");
  });

  it("focuses the segment at the requested time", async () => {
    const scrollMock = vi.fn();
    Element.prototype.scrollIntoView = scrollMock;
    loadMock.mockResolvedValue([
      segment("s0", "Mở đầu", "Opening", 0),
      segment("s1", "Ngân sách", "Budget", 65_000),
      segment("s2", "Kết thúc", "Closing", 130_000),
    ]);

    render(<TranscriptHistoryFeed roomId="rm_1" languages={["en-US"]} focusTimeMs={70_000} />);

    expect(await screen.findByText("Budget")).toBeInTheDocument();
    const targetItem = screen.getByText("Budget").closest("li");
    expect(targetItem).toHaveAttribute("data-focused", "true");
    await waitFor(() => {
      expect(scrollMock).toHaveBeenCalledTimes(1);
      expect(scrollMock).toHaveBeenCalledWith({ block: "center" });
    });

    // Typing a search query after a jump must still filter segments without getting cleared.
    fireEvent.change(screen.getByLabelText("Tìm kiếm trong biên bản"), {
      target: { value: "Closing" },
    });
    expect(screen.getByLabelText("Tìm kiếm trong biên bản")).toHaveValue("Closing");
    expect(screen.queryByText("Budget")).not.toBeInTheDocument();
    expect(screen.getByText("Closing")).toBeInTheDocument();
  });

  it("uses injected loadSegments loader when provided", async () => {
    const customLoader = vi.fn().mockResolvedValue([segment("s9", "Custom", "Tùy chỉnh", 0)]);
    render(<TranscriptHistoryFeed languages={["vi-VN"]} loadSegments={customLoader} />);
    expect(await screen.findByText("Tùy chỉnh")).toBeInTheDocument();
    expect(customLoader).toHaveBeenCalledWith("vi-VN");
    expect(loadMock).not.toHaveBeenCalled();
  });
});
