import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  exportAdminAuditLogsCsv,
  forceEndAdminRoom,
  getAdminKillswitch,
  getAdminSystemBanner,
  getAdminWorkerHealth,
  listAdminAuditLogs,
  listAdminLiveRooms,
  updateAdminKillswitch,
  updateAdminSystemBanner,
} from "@/lib/admin-api";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import AdminOperationsPage from "./page";

vi.mock("@/lib/admin-api", () => ({
  listAdminLiveRooms: vi.fn(),
  forceEndAdminRoom: vi.fn(),
  getAdminKillswitch: vi.fn(),
  updateAdminKillswitch: vi.fn(),
  getAdminSystemBanner: vi.fn(),
  updateAdminSystemBanner: vi.fn(),
  getAdminWorkerHealth: vi.fn(),
  listAdminAuditLogs: vi.fn(),
  exportAdminAuditLogsCsv: vi.fn(),
}));

describe("AdminOperationsPage", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setCurrentLocale("en");
    vi.mocked(listAdminLiveRooms).mockResolvedValue({
      items: [
        {
          id: "room-1",
          roomCode: "LIVE123",
          title: "Town Hall",
          hostId: "h-1",
          hostEmail: "host@example.com",
          status: "ACTIVE",
          sourceLang: "vi-VN",
          targetLangs: ["en-US"],
          listenerCount: 42,
          ttsLanguages: ["en-US"],
          startedAt: "2026-12-11T00:00:00Z",
          durationSeconds: 300,
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });
    vi.mocked(getAdminWorkerHealth).mockResolvedValue({
      failedTranscriptExports: 2,
      pendingBillingJournals: 1,
      inflightBillingJournals: 0,
      activeRoomsCount: 1,
      redisOk: true,
      checkedAt: "2026-12-11T00:00:00Z",
    });
    vi.mocked(getAdminKillswitch).mockResolvedValue({
      textOnlyGlobal: false,
      disabledProviders: [],
      disabledLanguages: [],
      providerErrorCounts5xx: { azure_speech: 5 },
      updatedAt: null,
      updatedBy: null,
      reason: null,
    });
    vi.mocked(getAdminSystemBanner).mockResolvedValue({
      enabled: true,
      severity: "warning",
      messageVi: "Bao tri",
      messageEn: "Maintenance",
      expiresAt: "2026-12-12T10:30:00Z",
      updatedAt: null,
    });
    vi.mocked(listAdminAuditLogs).mockResolvedValue({
      items: [
        {
          id: "log-1",
          adminId: "adm-1",
          adminEmail: "admin@example.com",
          action: "ROOM_FORCE_END",
          targetType: "ROOM",
          targetId: "room-1",
          reason: "Abuse shutdown",
          beforeJson: { status: "ACTIVE" },
          afterJson: { status: "ENDED" },
          ipAddress: "127.0.0.1",
          createdAt: "2026-12-11T00:05:00Z",
        },
      ],
      total: 1,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });
  });

  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("handles live room force end, killswitch update, and audit logs diff + CSV export", async () => {
    vi.mocked(forceEndAdminRoom).mockResolvedValue({
      roomId: "room-1",
      roomCode: "LIVE123",
      status: "ENDED",
      endedAt: "2026-12-11T00:05:00Z",
    });
    vi.mocked(updateAdminKillswitch).mockResolvedValue({
      textOnlyGlobal: true,
      disabledProviders: [],
      disabledLanguages: [],
      providerErrorCounts5xx: {},
      updatedAt: "2026-12-11T00:06:00Z",
      updatedBy: "adm-1",
      reason: "Outage",
    });
    vi.mocked(updateAdminSystemBanner).mockResolvedValue({
      enabled: true,
      severity: "warning",
      messageVi: "Vi",
      messageEn: "En",
      expiresAt: null,
      updatedAt: "2026-12-11T00:07:00Z",
    });

    const origCreate = URL.createObjectURL;
    const origRevoke = URL.revokeObjectURL;
    URL.createObjectURL = vi.fn(() => "blob:audit");
    URL.revokeObjectURL = vi.fn();
    vi.mocked(exportAdminAuditLogsCsv).mockResolvedValue(new Blob(["ID\n"]));

    try {
      render(
        <I18nProvider>
          <AdminOperationsPage />
        </I18nProvider>
      );

      // Tab 1: Live Rooms
      expect(await screen.findByText("LIVE123")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Force End" }));
      fireEvent.change(screen.getByLabelText("Audit reason (required)"), {
        target: { value: "Emergency stop" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Confirm Action" }));
      await waitFor(() => {
        expect(forceEndAdminRoom).toHaveBeenCalledWith("room-1", "Emergency stop");
      });

      // Tab 2: System Ops (killswitch + bannerExpires hydration check)
      fireEvent.click(screen.getByRole("button", { name: "AI Kill-switch, Banner & Workers" }));
      expect(await screen.findByText(/azure_speech 5xx: 5/)).toBeInTheDocument();
      const bannerExpiresInput = screen.getByLabelText("Auto-hide at (optional)") as HTMLInputElement;
      expect(bannerExpiresInput.value).not.toBe("");

      fireEvent.change(screen.getByLabelText("English Message"), {
        target: { value: "Updated notice" },
      });
      const reasonInputs = screen.getAllByLabelText("Audit reason (required)");
      fireEvent.change(reasonInputs[1], { target: { value: "Preserve expiry" } });
      fireEvent.click(screen.getByRole("button", { name: "Save System Banner" }));
      await waitFor(() => {
        expect(updateAdminSystemBanner).toHaveBeenCalledWith(
          expect.objectContaining({
            messageEn: "Updated notice",
            clearExpiresAt: false,
            expiresAt: expect.any(String),
          })
        );
      });

      fireEvent.click(screen.getByLabelText("Enable global Text-only mode (disable all TTS)"));
      fireEvent.change(reasonInputs[0], { target: { value: "AWS TTS outage" } });
      fireEvent.click(screen.getByRole("button", { name: "Save Kill-switch" }));
      await waitFor(() => {
        expect(updateAdminKillswitch).toHaveBeenCalledWith(
          expect.objectContaining({ textOnlyGlobal: true, reason: "AWS TTS outage" })
        );
      });

      // Tab 3: Audit Logs + Diff Modal + CSV
      fireEvent.click(screen.getByRole("button", { name: "Audit Logs" }));
      expect(await screen.findByText("ROOM_FORCE_END")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "View Diff" }));
      expect(screen.getByText(/Audit Log Diff Details/)).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "Close" }));

      fireEvent.click(screen.getByRole("button", { name: "Export Audit CSV" }));
      await waitFor(() => {
        expect(exportAdminAuditLogsCsv).toHaveBeenCalled();
      });
    } finally {
      URL.createObjectURL = origCreate;
      URL.revokeObjectURL = origRevoke;
    }
  });
});
