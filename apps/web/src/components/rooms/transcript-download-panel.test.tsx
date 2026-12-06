import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { startUrlDownload } from "@/lib/download";
import { getTranscriptDownloadUrl } from "@/lib/room-api";
import { TranscriptDownloadPanel } from "./transcript-download-panel";

vi.mock("@/lib/download", () => ({ startUrlDownload: vi.fn() }));
vi.mock("@/lib/room-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-api")>()),
  getTranscriptDownloadUrl: vi.fn(),
}));

const getUrlMock = vi.mocked(getTranscriptDownloadUrl);
const startDownloadMock = vi.mocked(startUrlDownload);

describe("TranscriptDownloadPanel", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("downloads a format through the presigned URL with the chosen subtitle language", async () => {
    getUrlMock.mockResolvedValue({ downloadUrl: "https://s3/ja.srt", expiresInSec: 3600 });
    render(<TranscriptDownloadPanel roomId="rm_1" languages={["en-US", "ja-JP"]} ephemeralToken="eph" />);

    fireEvent.change(screen.getByRole("combobox"), { target: { value: "ja-JP" } });
    fireEvent.click(screen.getByRole("button", { name: "Tải biên bản định dạng SRT" }));

    await waitFor(() => expect(startDownloadMock).toHaveBeenCalledWith("https://s3/ja.srt"));
    expect(getUrlMock).toHaveBeenCalledWith("rm_1", { format: "srt", lang: "ja-JP" }, "eph");
  });

  it("marks formats outside the current plan as locked but keeps them clickable", async () => {
    getUrlMock.mockResolvedValue({ downloadUrl: "https://s3/t.csv", expiresInSec: 3600 });
    render(<TranscriptDownloadPanel roomId="rm_1" languages={["en-US"]} planFormats={["txt", "md"]} />);

    expect(screen.getAllByLabelText("Gói hiện tại không có định dạng này")).toHaveLength(3);
    expect(screen.getByText(/Định dạng có biểu tượng khoá/)).toBeInTheDocument();
    // A single language needs no subtitle language picker.
    expect(screen.queryByRole("combobox")).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tải biên bản định dạng CSV" }));
    await waitFor(() => expect(startDownloadMock).toHaveBeenCalledWith("https://s3/t.csv"));
  });

  it("shows no lock hint when the plan formats are unknown (listener view)", () => {
    render(<TranscriptDownloadPanel roomId="rm_1" languages={["en-US"]} />);
    expect(screen.queryByLabelText("Gói hiện tại không có định dạng này")).not.toBeInTheDocument();
    expect(screen.queryByText(/Định dạng có biểu tượng khoá/)).not.toBeInTheDocument();
  });

  it("shows the translated API error and does not start a download", async () => {
    getUrlMock.mockRejectedValue(new ApiError(410, "TRANSCRIPT_DELETED", "Transcript deleted"));
    render(<TranscriptDownloadPanel roomId="rm_1" languages={["en-US"]} />);

    fireEvent.click(screen.getByRole("button", { name: "Tải biên bản định dạng TXT" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("Biên bản đã bị xóa hoặc đã hết hạn lưu trữ.");
    expect(startDownloadMock).not.toHaveBeenCalled();
  });

  it("renders only allowedFormats and uses requestDownloadUrl when provided", async () => {
    const customRequest = vi
      .fn()
      .mockResolvedValue({ downloadUrl: "https://cdn.example/shared.srt" });
    render(
      <TranscriptDownloadPanel
        languages={["vi-VN"]}
        allowedFormats={["txt", "srt"]}
        requestDownloadUrl={customRequest}
      />
    );

    expect(screen.getByRole("button", { name: "Tải biên bản định dạng TXT" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Tải biên bản định dạng SRT" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Tải biên bản định dạng CSV" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tải biên bản định dạng SRT" }));
    await waitFor(() => expect(customRequest).toHaveBeenCalledWith("srt", "vi-VN"));
    expect(startDownloadMock).toHaveBeenCalledWith("https://cdn.example/shared.srt");
  });
});
