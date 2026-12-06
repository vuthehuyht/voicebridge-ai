import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { TranscriptStatusBadge, TranscriptStatusNotice } from "./transcript-status-notice";

describe("TranscriptStatusBadge", () => {
  it("labels each transcript status", () => {
    const { rerender } = render(<TranscriptStatusBadge status="READY" />);
    expect(screen.getByText("Sẵn sàng")).toBeInTheDocument();
    rerender(<TranscriptStatusBadge status="DELETED" />);
    expect(screen.getByText("Đã xoá")).toBeInTheDocument();
  });
});

describe("TranscriptStatusNotice", () => {
  it("renders nothing once the transcript is READY", () => {
    const { container } = render(<TranscriptStatusNotice status="READY" onRefresh={vi.fn()} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("offers a refresh only while the export is PENDING", () => {
    const onRefresh = vi.fn();
    const { rerender } = render(<TranscriptStatusNotice status="PENDING" onRefresh={onRefresh} />);
    fireEvent.click(screen.getByRole("button", { name: "Kiểm tra lại" }));
    expect(onRefresh).toHaveBeenCalledTimes(1);

    rerender(<TranscriptStatusNotice status="PENDING" onRefresh={onRefresh} isRefreshing />);
    expect(screen.getByRole("button", { name: "Kiểm tra lại" })).toBeDisabled();

    rerender(<TranscriptStatusNotice status="DELETED" onRefresh={onRefresh} />);
    expect(screen.getByText(/đã hết thời hạn lưu trữ/)).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
  });
});
