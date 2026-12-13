import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { CreateRoomCard } from "./create-room-card";
import { DEFAULT_FREE_ENTITLEMENTS, type PlanEntitlements } from "@/lib/plan-api";

const BUSINESS_ENTITLEMENTS: PlanEntitlements = {
  ...DEFAULT_FREE_ENTITLEMENTS,
  allowedRoomModes: ["1_ON_1", "BROADCAST"],
  maxTargetLangs: 6,
  maxListeners: 300,
  maxConcurrentRooms: 3,
  maxRoomDurationMinutes: null,
  allowTts: true,
  allowListenerDownload: true,
  allowAutoTopup: true,
};

describe("CreateRoomCard", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("fails closed to FREE entitlements when entitlements prop is omitted", () => {
    const onCreateRoom = vi.fn();
    render(
      <CreateRoomCard
        initialSourceLang="vi-VN"
        initialTargetLangs={["en-US", "ja-JP"]}
        onCreateRoom={onCreateRoom}
      />
    );

    expect(screen.getByText(/tối đa 15 phút\/phòng/i)).toBeInTheDocument();
    expect(screen.getByText(/đã chọn 1\/1 ngôn ngữ đích/i)).toBeInTheDocument();

    const broadcastBtn = screen.getByRole("button", { name: /broadcast/i });
    expect(broadcastBtn).toBeDisabled();
    expect(broadcastBtn).toHaveTextContent(/mở khóa từ gói pro/i);
    expect(broadcastBtn).not.toHaveTextContent(/tối đa 2 người nghe/i);

    const downloadCheckbox = screen.getByRole("checkbox");
    expect(downloadCheckbox).toBeDisabled();
    expect(downloadCheckbox).not.toBeChecked();
    expect(screen.getByText("BUSINESS+")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /tạo & mở phòng dịch ngay/i }));
    expect(onCreateRoom).toHaveBeenCalledWith({
      title: "",
      mode: "1_ON_1",
      sourceLang: "vi-VN",
      targetLangs: ["en-US"],
      allowTranscriptDownload: false,
    });
  });

  it("unlocks Broadcast, multiple target languages, and listener download for BUSINESS entitlements", () => {
    const onCreateRoom = vi.fn();
    const { rerender } = render(
      <CreateRoomCard
        initialSourceLang="vi-VN"
        initialTargetLangs={["en-US", "ja-JP"]}
        planCode="BUSINESS"
        entitlements={BUSINESS_ENTITLEMENTS}
        onCreateRoom={onCreateRoom}
      />
    );

    expect(screen.queryByText(/phút\/phòng/i)).toBeNull();
    const broadcastBtn = screen.getByRole("button", { name: /broadcast/i });
    expect(broadcastBtn).toBeEnabled();
    expect(broadcastBtn).toHaveTextContent(/tối đa 300 người nghe/i);

    const downloadCheckbox = screen.getByRole("checkbox");
    expect(downloadCheckbox).toBeEnabled();
    expect(downloadCheckbox).toBeChecked();

    fireEvent.change(screen.getByLabelText(/tên phòng họp/i), {
      target: { value: "Keynote Q4" },
    });
    fireEvent.click(screen.getByRole("button", { name: /tạo & mở phòng dịch ngay/i }));
    expect(onCreateRoom).toHaveBeenCalledWith({
      title: "Keynote Q4",
      mode: "BROADCAST",
      sourceLang: "vi-VN",
      targetLangs: ["en-US", "ja-JP"],
      allowTranscriptDownload: true,
    });

    // When entitlements tighten back to FREE, mode/languages/download clamp immediately
    rerender(
      <CreateRoomCard
        initialSourceLang="vi-VN"
        initialTargetLangs={["en-US", "ja-JP"]}
        planCode="FREE"
        entitlements={DEFAULT_FREE_ENTITLEMENTS}
        onCreateRoom={onCreateRoom}
      />
    );
    expect(screen.getByText(/đã chọn 1\/1 ngôn ngữ đích/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /broadcast/i })).toBeDisabled();
    expect(screen.getByRole("checkbox")).toBeDisabled();
  });

  it("keeps the FREE header readable in English: singular copy and no mid-phrase wrapping", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <CreateRoomCard
          initialSourceLang="vi-VN"
          initialTargetLangs={["en-US"]}
          onCreateRoom={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.queryByText(/1 target languages/)).not.toBeInTheDocument();
    expect(
      screen.getByText(/Choose a mode, a source language, and target languages for listeners \(max 1\)\./)
    ).toBeInTheDocument();
    const badge = screen.getByText("Selected 1/1 languages");
    expect(badge).toHaveClass("whitespace-nowrap", "shrink-0");
    expect(screen.getByText("(FREE plan: max 15 min/room)")).toHaveClass("whitespace-nowrap");
    expect(
      screen.getByText("Allow listeners to download transcripts (.TXT/.SRT)")
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create & open translation room" })).toHaveClass(
      "whitespace-nowrap",
      "shrink-0"
    );
  });

  it("renders English copy, Vietnamese option label, and en-US listener count when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <CreateRoomCard
          initialSourceLang="en-US"
          initialTargetLangs={["vi-VN"]}
          planCode="ENTERPRISE"
          entitlements={{ ...BUSINESS_ENTITLEMENTS, maxListeners: 1000 }}
          onCreateRoom={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("Create a new translation room")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Vietnamese" })).toBeInTheDocument();
    expect(screen.getByText(/Up to 1,000 QR listeners/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create & open translation room" })).toBeInTheDocument();
  });
});
