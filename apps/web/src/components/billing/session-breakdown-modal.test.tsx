import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { saveBlobAs } from "@/lib/download";
import { type SessionBreakdownResponse, downloadSessionBreakdownCsv } from "@/lib/wallet-api";
import { SessionBreakdownModal } from "./session-breakdown-modal";

vi.mock("@/lib/wallet-api", () => ({ downloadSessionBreakdownCsv: vi.fn() }));
vi.mock("@/lib/download", () => ({ saveBlobAs: vi.fn() }));

const BREAKDOWN = {
  roomId: "room-1",
  roomTitle: "Weekly sync",
  sttCredits: "10.00",
  mtCredits: "5.00",
  ttsCredits: "3.00",
  listenerCredits: "2.00",
  totalCredits: "20.00",
  intervals: [
    {
      intervalIndex: 1,
      durationSeconds: "15",
      listenerSeconds: 30,
      mtCharacterCount: 120,
      ttsCharacterCount: 80,
      creditsDeducted: "1.50",
    },
  ],
} as SessionBreakdownResponse;

describe("SessionBreakdownModal", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders the 4 cost cells and the interval rows, and closes on Escape", () => {
    const onClose = vi.fn();
    render(<SessionBreakdownModal breakdown={BREAKDOWN} onClose={onClose} />);

    expect(screen.getByText("Đối soát phiên: Weekly sync")).toBeInTheDocument();
    for (const label of ["STT", "MT Dịch", "TTS Giọng nói", "Người nghe"]) {
      expect(screen.getByText(label)).toBeInTheDocument();
    }
    expect(screen.getByText("120 / 80")).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("exports the session CSV", async () => {
    const blob = new Blob(["a,b"]);
    vi.mocked(downloadSessionBreakdownCsv).mockResolvedValue(blob);
    render(<SessionBreakdownModal breakdown={BREAKDOWN} onClose={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Xuất CSV" }));

    await waitFor(() =>
      expect(saveBlobAs).toHaveBeenCalledWith(blob, "session-breakdown-room-1.csv")
    );
  });

  it("shows a CSV export failure inside the modal", async () => {
    vi.mocked(downloadSessionBreakdownCsv).mockRejectedValue(
      new ApiError(404, "NOT_FOUND", "Không tìm thấy phiên.")
    );
    render(<SessionBreakdownModal breakdown={BREAKDOWN} onClose={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: "Xuất CSV" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không tìm thấy tài nguyên được yêu cầu."
    );
  });
});
