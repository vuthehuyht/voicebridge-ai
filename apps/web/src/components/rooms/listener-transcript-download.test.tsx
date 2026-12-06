import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { type RoomItem, getRoom } from "@/lib/room-api";
import { ListenerTranscriptDownload } from "./listener-transcript-download";

vi.mock("@/lib/room-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-api")>()),
  getRoom: vi.fn(),
}));

const getRoomMock = vi.mocked(getRoom);

function room(overrides: Partial<RoomItem>): RoomItem {
  return {
    roomId: "rm_1",
    sourceLang: "vi-VN",
    targetLangs: ["en-US"],
    allowListenerDownload: true,
    transcriptStatus: "READY",
    ...overrides,
  } as RoomItem;
}

describe("ListenerTranscriptDownload", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("renders nothing when the Host did not allow listener downloads", async () => {
    getRoomMock.mockResolvedValue(room({ allowListenerDownload: false }));
    const { container } = render(<ListenerTranscriptDownload roomId="rm_1" ephemeralToken="eph" />);
    await waitFor(() => expect(getRoomMock).toHaveBeenCalledWith("rm_1", "eph"));
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the pending notice, then the download buttons after a refresh", async () => {
    getRoomMock.mockResolvedValueOnce(room({ transcriptStatus: "PENDING" }));
    getRoomMock.mockResolvedValueOnce(room({ transcriptStatus: "READY" }));
    render(<ListenerTranscriptDownload roomId="rm_1" ephemeralToken="eph" />);

    fireEvent.click(await screen.findByRole("button", { name: "Kiểm tra lại" }));

    expect(
      await screen.findByRole("button", { name: "Tải biên bản định dạng TXT" })
    ).toBeInTheDocument();
    expect(getRoomMock).toHaveBeenCalledTimes(2);
  });

  it("hides Host-oriented FAILED and DELETED hints from listeners", async () => {
    getRoomMock.mockResolvedValue(room({ transcriptStatus: "FAILED" }));
    const { container } = render(<ListenerTranscriptDownload roomId="rm_1" ephemeralToken="eph" />);
    await waitFor(() => expect(getRoomMock).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });

  it("offers source-language subtitles next to the target languages", async () => {
    getRoomMock.mockResolvedValue(room({ sourceLang: "vi-VN", targetLangs: ["en-US"] }));
    render(<ListenerTranscriptDownload roomId="rm_1" ephemeralToken="eph" />);

    const select = await screen.findByRole("combobox");
    expect(Array.from((select as HTMLSelectElement).options, (o) => o.value)).toEqual([
      "en-US",
      "vi-VN",
    ]);
  });

  it("stays hidden when the room can no longer be read", async () => {
    getRoomMock.mockRejectedValue(new Error("expired"));
    const { container } = render(<ListenerTranscriptDownload roomId="rm_1" ephemeralToken="eph" />);
    await waitFor(() => expect(getRoomMock).toHaveBeenCalled());
    expect(container).toBeEmptyDOMElement();
  });
});
