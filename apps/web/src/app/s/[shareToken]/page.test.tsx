import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import {
  type SharedTranscriptMeta,
  getAllSharedTranscripts,
  getSharedDownloadUrl,
  getSharedSummary,
  getSharedTranscriptMeta,
} from "@/lib/share-link-api";
import SharedTranscriptPage from "./page";

vi.mock("next/navigation", () => ({
  usePathname: () => "/s/pub-share-token-123/",
}));
vi.mock("@/lib/share-link-api", () => ({
  getSharedTranscriptMeta: vi.fn(),
  getAllSharedTranscripts: vi.fn(),
  getSharedSummary: vi.fn(),
  getSharedDownloadUrl: vi.fn(),
}));

const metaMock = vi.mocked(getSharedTranscriptMeta);
const segmentsMock = vi.mocked(getAllSharedTranscripts);
const summaryMock = vi.mocked(getSharedSummary);
const downloadMock = vi.mocked(getSharedDownloadUrl);

const BASE_META: SharedTranscriptMeta = {
  roomTitle: "Public Keynote",
  sourceLang: "en-US",
  targetLangs: ["vi-VN"],
  startedAt: "2026-12-09T09:00:00Z",
  endedAt: "2026-12-09T09:30:00Z",
  totalDurationSec: 1800,
  exportStatus: "READY",
  summaryAvailable: true,
  includeSummary: true,
  allowDownload: false,
  exportFormats: [],
  linkExpiresAt: "2026-12-16T09:30:00Z",
};

describe("SharedTranscriptPage (/s/[shareToken])", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders invalid link screen on 404", async () => {
    metaMock.mockRejectedValue(new ApiError(404, "SHARE_LINK_NOT_FOUND", "Not found"));
    render(<SharedTranscriptPage />);
    expect(
      await screen.findByRole("heading", { name: "Link không tồn tại hoặc đã hết hạn" })
    ).toBeInTheDocument();
  });

  it("renders retry screen on 429 rate limit", async () => {
    metaMock.mockRejectedValueOnce(new ApiError(429, "SHARE_LINK_RATE_LIMITED", "Too many"));
    metaMock.mockResolvedValueOnce({ ...BASE_META, includeSummary: false, summaryAvailable: false });
    segmentsMock.mockResolvedValue([]);

    render(<SharedTranscriptPage />);
    expect(await screen.findByRole("heading", { name: "Quá nhiều yêu cầu" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));
    expect(await screen.findByRole("heading", { name: "Public Keynote" })).toBeInTheDocument();
  });

  it("hides summary tab when unavailable and hides download panel when allowDownload is false", async () => {
    metaMock.mockResolvedValue({
      ...BASE_META,
      includeSummary: false,
      summaryAvailable: false,
      allowDownload: false,
      exportStatus: "PENDING",
    });
    segmentsMock.mockResolvedValue([
      {
        segmentId: "s1",
        seqStart: 1,
        seqEnd: 1,
        isFinal: true,
        sourceLang: "en-US",
        sourceText: "Hello",
        targetLang: "vi-VN",
        translatedText: "Xin chào",
        ttsAudioUrl: null,
        startTimeMs: 0,
        endTimeMs: 1000,
        ts: 1000,
      },
    ]);

    render(<SharedTranscriptPage />);
    expect(await screen.findByText("Xin chào")).toBeInTheDocument();
    expect(screen.getByText(/Đang hoàn tất biên bản/)).toBeInTheDocument();
    expect(screen.queryByRole("tab", { name: "Tóm tắt AI" })).not.toBeInTheDocument();
    expect(screen.queryByText("Tải biên bản")).not.toBeInTheDocument();
  });

  it("hides Summary .md download when allowDownload=false and supports timestamp jump", async () => {
    Element.prototype.scrollIntoView = vi.fn();
    metaMock.mockResolvedValue({ ...BASE_META, allowDownload: false });
    segmentsMock.mockResolvedValue([
      {
        segmentId: "s1",
        seqStart: 1,
        seqEnd: 1,
        isFinal: true,
        sourceLang: "en-US",
        sourceText: "Budget discussion",
        targetLang: "vi-VN",
        translatedText: "Thảo luận ngân sách",
        ttsAudioUrl: null,
        startTimeMs: 65_000,
        endTimeMs: 68_000,
        ts: 65_000,
      },
    ]);
    summaryMock.mockResolvedValue({
      roomId: "rm_hidden",
      generatedAt: "2026-12-09T10:00:00Z",
      modelId: "haiku",
      creditsCharged: "15.00",
      cached: true,
      summariesByLang: {
        "vi-VN": {
          overview: "Tóm tắt nội dung",
          keyTakeaways: [{ timestamp: "01:05", topic: "Ngân sách", summary: "Chi tiết" }],
          actionItems: ["Chốt kế hoạch"],
        },
      },
    });

    render(<SharedTranscriptPage />);
    expect(await screen.findByText("Thảo luận ngân sách")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "Tóm tắt AI" }));
    expect(await screen.findByText("Tóm tắt nội dung")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải .md" })).not.toBeInTheDocument();
    expect(screen.queryByText(/Tóm tắt AI \(/)).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /\[01:05\]/ }));
    expect(screen.getByRole("tab", { name: "Nội dung bản dịch" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    const focused = (await screen.findByText("Thảo luận ngân sách")).closest("li");
    expect(focused).toHaveAttribute("data-focused", "true");
  });

  it("shows download panel with allowed formats when allowDownload=true and READY", async () => {
    metaMock.mockResolvedValue({
      ...BASE_META,
      allowDownload: true,
      exportFormats: ["txt", "srt"],
      includeSummary: false,
      summaryAvailable: false,
    });
    segmentsMock.mockResolvedValue([]);
    downloadMock.mockResolvedValue({ downloadUrl: "https://cdn.example/f.txt", expiresInSec: 3600 });

    render(<SharedTranscriptPage />);
    expect(await screen.findByRole("button", { name: "Tải biên bản định dạng TXT" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tải biên bản định dạng SRT" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải biên bản định dạng CSV" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tải biên bản định dạng TXT" }));
    await waitFor(() =>
      expect(downloadMock).toHaveBeenCalledWith("pub-share-token-123", { format: "txt", lang: "vi-VN" })
    );
  });

  it("shows an error alert when loading shared AI summary fails", async () => {
    metaMock.mockResolvedValue({ ...BASE_META });
    segmentsMock.mockResolvedValue([]);
    summaryMock.mockRejectedValue(new Error("summary failed"));

    render(<SharedTranscriptPage />);
    fireEvent.click(await screen.findByRole("tab", { name: "Tóm tắt AI" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Không thể tải bản tóm tắt AI.");
  });
});
