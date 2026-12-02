import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import type { RoomItem } from "@/lib/room-api";
import { RoomConfigDrawer } from "./room-config-drawer";

const ROOM = {
  roomId: "room-1",
  sourceLang: "vi-VN",
  targetLangs: ["en-US", "xx-XX"],
  allowListenerDownload: false,
} as RoomItem;

function renderDrawer(overrides: Partial<React.ComponentProps<typeof RoomConfigDrawer>> = {}) {
  const props = {
    room: ROOM,
    isLocked: false,
    isBusy: false,
    selectedLangs: ["en-US"],
    onToggleLang: vi.fn(),
    onSaveLanguages: vi.fn(),
    onToggleDownloadPermission: vi.fn(),
    ...overrides,
  };
  render(<RoomConfigDrawer {...props} />);
  return props;
}

describe("RoomConfigDrawer", () => {
  it("lets the Host pick target languages other than the source language in the lobby", () => {
    const props = renderDrawer();

    expect(screen.queryByRole("button", { name: "Tiếng Việt" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Japanese" }));
    fireEvent.click(screen.getByRole("button", { name: "Lưu ngôn ngữ đích" }));
    fireEvent.click(screen.getByRole("button", { name: "Đang khóa tải" }));

    expect(props.onToggleLang).toHaveBeenCalledWith("ja-JP");
    expect(props.onSaveLanguages).toHaveBeenCalledTimes(1);
    expect(props.onToggleDownloadPermission).toHaveBeenCalledTimes(1);
  });

  it("disables saving when no target language is selected", () => {
    renderDrawer({ selectedLangs: [] });

    expect(screen.getByRole("button", { name: "Lưu ngôn ngữ đích" })).toBeDisabled();
  });

  it("shows read-only language chips and a disabled permission toggle once locked", () => {
    renderDrawer({ isLocked: true, room: { ...ROOM, allowListenerDownload: true } });

    expect(screen.getByText("English (US)")).toBeInTheDocument();
    expect(screen.getByText("xx-XX")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Lưu ngôn ngữ đích" })).toBeNull();
    expect(screen.getByRole("button", { name: "Đang cho phép tải" })).toBeDisabled();
  });
});
