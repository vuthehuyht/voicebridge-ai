import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { createShareLink, listShareLinks, revokeShareLink } from "@/lib/share-link-api";
import { ShareTranscriptDialog } from "./share-transcript-dialog";

vi.mock("@/lib/share-link-api", () => ({
  createShareLink: vi.fn(),
  listShareLinks: vi.fn(),
  revokeShareLink: vi.fn(),
}));

const createMock = vi.mocked(createShareLink);
const listMock = vi.mocked(listShareLinks);
const revokeMock = vi.mocked(revokeShareLink);

describe("ShareTranscriptDialog", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("creates a link and displays the URL once, and locks allowDownload below BUSINESS", async () => {
    listMock.mockResolvedValue({ items: [] });
    createMock.mockResolvedValue({
      id: "lnk-1",
      url: "https://example.com/s/secret-tok",
      tokenHint: "-tok",
      includeSummary: true,
      allowDownload: false,
      expiresAt: "2026-12-16T10:00:00Z",
      createdAt: "2026-12-09T10:00:00Z",
    });

    render(<ShareTranscriptDialog roomId="rm_1" canAllowDownload={false} onClose={vi.fn()} />);

    await waitFor(() => expect(listMock).toHaveBeenCalledWith("rm_1"));
    const downloadCheckbox = screen.getByLabelText("Cho phép tải xuống file biên bản");
    expect(downloadCheckbox).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "Tạo link chia sẻ" }));

    expect(await screen.findByDisplayValue("https://example.com/s/secret-tok")).toBeInTheDocument();
    expect(createMock).toHaveBeenCalledWith("rm_1", {
      expiresInDays: 7,
      includeSummary: true,
      allowDownload: false,
    });
  });

  it("revokes an existing link and displays 409 limit errors", async () => {
    listMock.mockResolvedValue({
      items: [
        {
          id: "lnk-active",
          tokenHint: "abcd",
          includeSummary: true,
          allowDownload: true,
          expiresAt: "2026-12-16T10:00:00Z",
          revokedAt: null,
          accessCount: 3,
          lastAccessedAt: "2026-12-09T11:00:00Z",
          createdAt: "2026-12-09T10:00:00Z",
        },
      ],
    });
    revokeMock.mockResolvedValue(undefined);
    createMock.mockRejectedValue(
      new ApiError(409, "SHARE_LINK_LIMIT_REACHED", "Limit reached", { limit: 10 })
    );

    render(<ShareTranscriptDialog roomId="rm_1" canAllowDownload={true} onClose={vi.fn()} />);

    expect(await screen.findByText(/abcd/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Thu hồi" }));
    await waitFor(() => expect(revokeMock).toHaveBeenCalledWith("rm_1", "lnk-active"));
    expect(await screen.findByText("Đã thu hồi")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Tạo link chia sẻ" }));
    expect(
      await screen.findByText("Mỗi phòng chỉ được tạo tối đa 10 link chia sẻ đang hoạt động.")
    ).toBeInTheDocument();
  });
});
