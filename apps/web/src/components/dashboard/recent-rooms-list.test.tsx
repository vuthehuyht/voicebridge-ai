import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { RecentRoomsList, type RecentRoomItem } from "./recent-rooms-list";

const ROOMS: RecentRoomItem[] = [
  {
    id: "rm-1",
    code: "RM-0001",
    title: "Client Sync APAC",
    mode: "1-on-1",
    langs: "EN -> VI",
    status: "LIVE",
    duration: "12m 00s",
    cost: "90 Cr",
  },
  {
    id: "rm-2",
    code: "RM-0002",
    title: "Tech Summit Keynote",
    mode: "Broadcast",
    langs: "VI -> EN, JA",
    status: "ENDED",
    duration: "45m 10s",
    cost: "678 Cr",
  },
];

describe("RecentRoomsList", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders an empty state when there are no rooms", () => {
    render(<RecentRoomsList rooms={[]} />);
    expect(screen.getByText("Chưa có phòng dịch nào")).toBeInTheDocument();
  });

  it("renders a row per room with title, mode, status, and action label", () => {
    render(<RecentRoomsList rooms={ROOMS} />);

    expect(screen.getAllByText("Client Sync APAC").length).toBeGreaterThan(0);
    expect(screen.getAllByText("Tech Summit Keynote").length).toBeGreaterThan(0);
    expect(screen.getAllByText("LIVE").length).toBeGreaterThan(0);
    expect(screen.getAllByText("ENDED").length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "Vào lại phòng" }).length).toBe(2);
    expect(screen.getAllByRole("button", { name: "Lịch sử & AI" }).length).toBe(2);
  });

  it("filters rooms by search text (title or code)", () => {
    render(<RecentRoomsList rooms={ROOMS} />);

    fireEvent.change(screen.getByLabelText("Tìm kiếm phòng dịch"), {
      target: { value: "summit" },
    });

    expect(screen.getAllByText("Tech Summit Keynote").length).toBeGreaterThan(0);
    expect(screen.queryByText("Client Sync APAC")).not.toBeInTheDocument();
  });

  it("filters rooms by status", () => {
    render(<RecentRoomsList rooms={ROOMS} />);

    fireEvent.change(screen.getByLabelText("Lọc trạng thái phòng"), {
      target: { value: "ENDED" },
    });

    expect(screen.getAllByText("Tech Summit Keynote").length).toBeGreaterThan(0);
    expect(screen.queryByText("Client Sync APAC")).not.toBeInTheDocument();
  });

  it("invokes onRoomAction with the clicked room", () => {
    const onRoomAction = vi.fn();
    render(<RecentRoomsList rooms={ROOMS} onRoomAction={onRoomAction} />);

    fireEvent.click(screen.getAllByRole("button", { name: "Vào lại phòng" })[0]);

    expect(onRoomAction).toHaveBeenCalledWith(ROOMS[0]);
  });

  it("renders English headers, empty state, and action buttons when locale is en", () => {
    setCurrentLocale("en");
    const { rerender } = render(
      <I18nProvider>
        <RecentRoomsList rooms={[]} />
      </I18nProvider>
    );
    expect(screen.getByText("No translation rooms yet")).toBeInTheDocument();

    rerender(
      <I18nProvider>
        <RecentRoomsList rooms={ROOMS} />
      </I18nProvider>
    );
    expect(screen.getByText("Recent translation rooms")).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Rejoin room" }).length).toBeGreaterThan(0);
    expect(screen.getAllByRole("button", { name: "History & AI" }).length).toBeGreaterThan(0);
  });
});
