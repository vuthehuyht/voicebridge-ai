import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { RoomShareQrModal } from "./room-share-qr-modal";

vi.mock("@/lib/room-api", () => ({
  fetchRoomQrBlob: vi.fn(() => Promise.resolve(new Blob(["<svg></svg>"], { type: "image/svg+xml" }))),
}));

describe("RoomShareQrModal", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("renders room code, join URL, and fetched QR image when open", async () => {
    const createObjectUrlMock = vi.fn(() => "blob:mock-qr-svg");
    const revokeMock = vi.fn();
    Object.defineProperty(URL, "createObjectURL", {
      value: createObjectUrlMock,
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: revokeMock,
      configurable: true,
      writable: true,
    });
    const onClose = vi.fn();

    const { unmount } = render(
      <RoomShareQrModal
        isOpen={true}
        roomId="rm_123"
        roomCode="849-201"
        roomTitle="AI Summit 2026"
        joinUrl="http://localhost:3000/r/849-201"
        hasPasscode={true}
        onClose={onClose}
      />
    );

    expect(screen.getByText("849-201")).toBeInTheDocument();
    expect(screen.getByDisplayValue("http://localhost:3000/r/849-201")).toBeInTheDocument();
    await waitFor(() => {
      expect(screen.getByAltText("Mã QR tham gia phòng 849-201")).toHaveAttribute(
        "src",
        "blob:mock-qr-svg"
      );
    });

    fireEvent.click(screen.getByRole("button", { name: "Hoàn tất" }));
    expect(onClose).toHaveBeenCalledTimes(1);
    expect(createObjectUrlMock).toHaveBeenCalledTimes(1);

    unmount();
    expect(revokeMock).toHaveBeenCalledWith("blob:mock-qr-svg");
  });

  it("renders English modal labels when locale is en", async () => {
    setCurrentLocale("en");
    Object.defineProperty(URL, "createObjectURL", {
      value: vi.fn(() => "blob:mock-qr-en"),
      configurable: true,
      writable: true,
    });
    Object.defineProperty(URL, "revokeObjectURL", {
      value: vi.fn(),
      configurable: true,
      writable: true,
    });

    render(
      <I18nProvider>
        <RoomShareQrModal
          isOpen={true}
          roomId="rm_en"
          roomCode="111-222"
          roomTitle="English Summit"
          joinUrl="http://localhost:3000/r/111-222"
          hasPasscode={true}
          onClose={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("Share translation room")).toBeInTheDocument();
    expect(await screen.findByAltText("Join QR code for room 111-222")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Done" })).toBeInTheDocument();
  });
});
