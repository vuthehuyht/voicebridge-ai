import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HostRoomsTable } from "./host-rooms-table";

describe("HostRoomsTable", () => {
  beforeEach(() => {
    setCurrentLocale("en");
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("shows Retry S3 Export only for FAILED exports and Revoke Link for active share links", () => {
    const onRetryExport = vi.fn();
    const onRevokeShareLink = vi.fn();

    render(
      <I18nProvider>
        <HostRoomsTable
          rooms={[
            {
              id: "rm-1",
              roomCode: "RM01",
              title: "Failed Export Room",
              mode: "BROADCAST",
              status: "ENDED",
              totalCreditsUsed: 12.5,
              totalDurationSec: 300,
              exportStatus: "FAILED",
              exportError: "S3 503",
              createdAt: "2026-12-10T00:00:00Z",
              shareLinks: [
                {
                  id: "lnk-active",
                  tokenHint: "abc123",
                  expiresAt: "2026-12-17T00:00:00Z",
                  revokedAt: null,
                  accessCount: 4,
                },
                {
                  id: "lnk-revoked",
                  tokenHint: "xyz999",
                  expiresAt: "2026-12-17T00:00:00Z",
                  revokedAt: "2026-12-10T01:00:00Z",
                  accessCount: 1,
                },
              ],
            },
          ]}
          onRetryExport={onRetryExport}
          onRevokeShareLink={onRevokeShareLink}
        />
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "Retry S3 Export" }));
    expect(onRetryExport).toHaveBeenCalledWith("rm-1");

    const revokeButtons = screen.getAllByRole("button", { name: "Revoke Link" });
    expect(revokeButtons).toHaveLength(1);
    fireEvent.click(revokeButtons[0]);
    expect(onRevokeShareLink).toHaveBeenCalledWith("lnk-active");
    expect(screen.getByText("Revoked")).toBeInTheDocument();
  });
});
