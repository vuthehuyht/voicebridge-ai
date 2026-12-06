import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api-base";
import { deleteRoomTranscripts } from "@/lib/room-api";
import { DeleteTranscriptDialog } from "./delete-transcript-dialog";

vi.mock("@/lib/room-api", () => ({ deleteRoomTranscripts: vi.fn() }));

const deleteMock = vi.mocked(deleteRoomTranscripts);

describe("DeleteTranscriptDialog", () => {
  afterEach(() => {
    vi.clearAllMocks();
  });

  it("focuses Cancel first and deletes only after confirmation", async () => {
    deleteMock.mockResolvedValue(undefined);
    const onDeleted = vi.fn();
    render(
      <DeleteTranscriptDialog roomId="rm_1" roomTitle="Keynote" onClose={vi.fn()} onDeleted={onDeleted} />
    );

    expect(screen.getByRole("button", { name: "Huỷ" })).toHaveFocus();
    expect(screen.getByText(/phòng Keynote sẽ bị xoá vĩnh viễn/)).toBeInTheDocument();
    expect(deleteMock).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Xoá vĩnh viễn" }));

    await waitFor(() => expect(onDeleted).toHaveBeenCalledTimes(1));
    expect(deleteMock).toHaveBeenCalledWith("rm_1");
  });

  it("keeps the dialog open with the error when the delete fails", async () => {
    deleteMock.mockRejectedValue(new ApiError(502, "BAD_GATEWAY", "S3 failed"));
    const onDeleted = vi.fn();
    render(
      <DeleteTranscriptDialog roomId="rm_1" roomTitle="Keynote" onClose={vi.fn()} onDeleted={onDeleted} />
    );

    fireEvent.click(screen.getByRole("button", { name: "Xoá vĩnh viễn" }));

    expect(await screen.findByRole("alert")).toBeInTheDocument();
    expect(onDeleted).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Xoá vĩnh viễn" })).not.toBeDisabled();
  });

  it("closes on Escape and on Cancel", () => {
    const onClose = vi.fn();
    render(<DeleteTranscriptDialog roomId="rm_1" roomTitle="Keynote" onClose={onClose} onDeleted={vi.fn()} />);

    fireEvent.keyDown(window, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Huỷ" }));

    expect(onClose).toHaveBeenCalledTimes(2);
  });
});
