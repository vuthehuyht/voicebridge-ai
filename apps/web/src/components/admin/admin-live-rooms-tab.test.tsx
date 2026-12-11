import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { AdminLiveRoomItem } from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AdminLiveRoomsTab } from "./admin-live-rooms-tab";

const mockRoom: AdminLiveRoomItem = {
  id: "room-1",
  roomCode: "LIVE123",
  title: "Town Hall",
  hostId: "h-1",
  hostEmail: "host@example.com",
  status: "ACTIVE",
  sourceLang: "vi-VN",
  targetLangs: ["en-US"],
  listenerCount: 25,
  ttsLanguages: ["en-US"],
  startedAt: "2026-12-11T00:00:00Z",
  durationSeconds: 125,
};

describe("AdminLiveRoomsTab", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("renders empty state when no rooms are active", () => {
    render(
      <I18nProvider>
        <AdminLiveRoomsTab
          rooms={[]}
          isLoading={false}
          onApplySearch={vi.fn()}
          onForceEndClick={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("No rooms are currently active.")).toBeInTheDocument();
  });

  it("submits search filter and triggers force end callback", () => {
    const onApplySearch = vi.fn();
    const onForceEndClick = vi.fn();
    render(
      <I18nProvider>
        <AdminLiveRoomsTab
          rooms={[mockRoom]}
          isLoading={false}
          onApplySearch={onApplySearch}
          onForceEndClick={onForceEndClick}
        />
      </I18nProvider>
    );

    expect(screen.getByText("LIVE123")).toBeInTheDocument();
    expect(screen.getByText("2m 5s")).toBeInTheDocument();

    fireEvent.change(screen.getByPlaceholderText("Search room code, title, or host email..."), {
      target: { value: "LIVE" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Search" }));
    expect(onApplySearch).toHaveBeenCalledWith("LIVE");

    fireEvent.click(screen.getByRole("button", { name: "Force End" }));
    expect(onForceEndClick).toHaveBeenCalledWith(mockRoom);
  });
});
