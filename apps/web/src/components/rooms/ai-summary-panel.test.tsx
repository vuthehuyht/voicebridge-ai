import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { type RoomSummary, generateRoomSummary, getRoomSummary } from "@/lib/room-api";
import { AiSummaryPanel, SummaryReadyView } from "./ai-summary-panel";

vi.mock("@/lib/room-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-api")>()),
  generateRoomSummary: vi.fn(),
  getRoomSummary: vi.fn(),
}));
vi.mock("@/lib/download", () => ({ saveBlobAs: vi.fn() }));

const generateMock = vi.mocked(generateRoomSummary);
const getSummaryMock = vi.mocked(getRoomSummary);
const saveBlobMock = vi.mocked(saveBlobAs);

const SAMPLE_SUMMARY: RoomSummary = {
  roomId: "rm_1",
  generatedAt: "2026-12-08T10:00:00Z",
  modelId: "global.anthropic.claude-haiku-4-5-20251001-v1:0",
  creditsCharged: "15.00",
  summariesByLang: {
    "vi-VN": {
      overview: "Cuộc họp về ví Credit.",
      keyTakeaways: [
        { timestamp: "02:15", topic: "Ví Credit", summary: "Trừ theo thứ tự Promo -> Plan -> Topup." },
      ],
      actionItems: ["Triển khai EP08-S3"],
    },
    "en-US": {
      overview: "Meeting about the Credit wallet.",
      keyTakeaways: [
        { timestamp: "02:15", topic: "Credit Wallet", summary: "Deducts Promo -> Plan -> Topup." },
      ],
      actionItems: ["Ship EP08-S3"],
    },
  },
  cached: false,
};

describe("AiSummaryPanel", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("generates a summary showing the plan price and renders it", async () => {
    generateMock.mockResolvedValue(SAMPLE_SUMMARY);
    const onStatusChange = vi.fn();
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="NONE"
        transcriptReady={true}
        aiSummaryLevel="SOURCE_ONLY"
        onStatusChange={onStatusChange}
        onJumpTo={vi.fn()}
      />
    );

    const btn = screen.getByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" });
    fireEvent.click(btn);

    expect(await screen.findByText("Cuộc họp về ví Credit.")).toBeInTheDocument();
    expect(generateMock).toHaveBeenCalledWith("rm_1");
    expect(screen.getByRole("button", { name: /\[02:15\] Ví Credit/ })).toBeInTheDocument();
    expect(screen.getByText("Triển khai EP08-S3")).toBeInTheDocument();
    expect(onStatusChange).toHaveBeenCalledWith("READY");
  });

  it("loads a stored summary, switches language and downloads markdown", async () => {
    getSummaryMock.mockResolvedValue({ ...SAMPLE_SUMMARY, cached: true });
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="READY"
        transcriptReady={true}
        aiSummaryLevel="MULTILINGUAL"
        onStatusChange={vi.fn()}
        onJumpTo={vi.fn()}
      />
    );

    expect(await screen.findByText("Cuộc họp về ví Credit.")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Ngôn ngữ tóm tắt"), { target: { value: "en-US" } });
    expect(screen.getByText("Meeting about the Credit wallet.")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tải .md" }));
    expect(saveBlobMock).toHaveBeenCalledTimes(1);
    expect(saveBlobMock.mock.calls[0][1]).toBe("summary-rm_1-en-US.md");
  });

  it("jumps to the takeaway time", async () => {
    getSummaryMock.mockResolvedValue({ ...SAMPLE_SUMMARY, cached: true });
    const onJumpTo = vi.fn();
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="READY"
        transcriptReady={true}
        aiSummaryLevel="SOURCE_ONLY"
        onStatusChange={vi.fn()}
        onJumpTo={onJumpTo}
      />
    );

    const btn = await screen.findByRole("button", { name: /\[02:15\]/ });
    fireEvent.click(btn);
    expect(onJumpTo).toHaveBeenCalledWith(135_000);
  });

  it("shows upgrade hint for plans without AI summary", () => {
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="NONE"
        transcriptReady={true}
        aiSummaryLevel="NONE"
        onStatusChange={vi.fn()}
        onJumpTo={vi.fn()}
      />
    );

    expect(screen.queryByRole("button", { name: /Tóm tắt AI/ })).not.toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Nâng cấp gói" })).toHaveAttribute(
      "href",
      "/dashboard/billing"
    );
  });

  it("reports in-progress and generation errors", async () => {
    generateMock.mockRejectedValueOnce(
      new ApiError(409, "SUMMARY_IN_PROGRESS", "Already running")
    );
    const onStatusChange = vi.fn();
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="NONE"
        transcriptReady={true}
        aiSummaryLevel="SOURCE_ONLY"
        onStatusChange={onStatusChange}
        onJumpTo={vi.fn()}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" }));
    await waitFor(() => expect(onStatusChange).toHaveBeenCalledWith("PROCESSING"));

    generateMock.mockRejectedValueOnce(
      new ApiError(502, "SUMMARY_GENERATION_FAILED", "Bedrock failed")
    );
    fireEvent.click(screen.getByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" }));
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent("chưa bị trừ Credit");
    expect(screen.getByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" })).toBeEnabled();
  });

  it("FAILED status mentions no charge", () => {
    render(
      <AiSummaryPanel
        roomId="rm_1"
        roomTitle="Weekly Sync"
        summaryStatus="FAILED"
        transcriptReady={true}
        aiSummaryLevel="SOURCE_ONLY"
        onStatusChange={vi.fn()}
        onJumpTo={vi.fn()}
      />
    );

    expect(screen.getByText(/chưa bị trừ Credit/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "✨ Tóm tắt AI (15 Cr)" })).toBeInTheDocument();
  });

  it("hides the .md download button in SummaryReadyView when allowDownload is false", () => {
    render(
      <SummaryReadyView
        roomTitle="Shared Room"
        langs={["vi-VN"]}
        activeLang="vi-VN"
        activeSummary={{
          overview: "Tóm tắt nội dung",
          keyTakeaways: [],
          actionItems: [],
        }}
        onSelectLang={vi.fn()}
        onJumpTo={vi.fn()}
        allowDownload={false}
      />
    );
    expect(screen.getByText("Tóm tắt nội dung")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải .md" })).not.toBeInTheDocument();
  });
});
