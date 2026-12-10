import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { saveBlobAs } from "@/lib/download";
import { setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import {
  type RoomAnalyticsResponse,
  downloadRoomAnalytics,
  getRoomAnalytics,
} from "@/lib/room-api";
import { SessionAnalyticsPanel } from "./session-analytics-panel";

vi.mock("@/lib/room-api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-api")>()),
  getRoomAnalytics: vi.fn(),
  downloadRoomAnalytics: vi.fn(),
}));
vi.mock("@/lib/download", () => ({ saveBlobAs: vi.fn() }));

const getAnalyticsMock = vi.mocked(getRoomAnalytics);
const downloadAnalyticsMock = vi.mocked(downloadRoomAnalytics);
const saveBlobMock = vi.mocked(saveBlobAs);

function makeAnalytics(overrides: Partial<RoomAnalyticsResponse> = {}): RoomAnalyticsResponse {
  return {
    roomId: "rm_an_1",
    roomCode: "849-201",
    roomTitle: "Tech Summit",
    status: "ENDED",
    sourceLang: "vi-VN",
    targetLangs: ["en-US", "ja-JP"],
    startedAt: "2026-12-11T10:00:00Z",
    endedAt: "2026-12-11T10:02:00Z",
    totalDurationSec: 120,
    peakListeners: 14,
    avgListeners: 9.5,
    analyticsLevel: "DETAILED_PDF",
    hasDetailedAnalytics: true,
    canExportCsv: true,
    canExportPdf: true,
    creditBreakdown: {
      sttCredits: "11.00",
      mtCredits: "3.50",
      ttsCredits: "4.00",
      listenerCredits: "1.50",
      totalCredits: "20.00",
      bucketBreakdown: { promo: "15.00", plan: "5.00", topup: "0.00" },
      totalAudioSeconds: "120.00",
      totalListenerSeconds: 1140,
      totalTranslatedChars: 1000,
      totalTtsChars: 1000,
    },
    timeline: [
      {
        intervalIndex: 1,
        startTime: "2026-12-11T10:00:00Z",
        endTime: "2026-12-11T10:00:15Z",
        elapsedSeconds: 0,
        durationSeconds: "15.00",
        peakListeners: 14,
        avgListeners: 10.0,
        listenerSeconds: 150,
        creditsDeducted: "5.00",
      },
    ],
    languageDistribution: [
      { languageCode: "en-US", listenerSeconds: 800, sharePercent: 70.2 },
      { languageCode: "ja-JP", listenerSeconds: 340, sharePercent: 29.8 },
    ],
    intervals: [
      {
        intervalIndex: 1,
        startTime: "2026-12-11T10:00:00Z",
        endTime: "2026-12-11T10:00:15Z",
        durationSeconds: "15.00",
        audioSeconds: "15.00",
        listenerSeconds: 150,
        mtCharacterCount: 250,
        ttsCharacterCount: 200,
        creditsDeducted: "5.00",
        deductedBreakdown: { promo: "5.00", plan: "0.00", topup: "0.00" },
      },
    ],
    ...overrides,
  };
}

describe("SessionAnalyticsPanel", () => {
  afterEach(() => {
    setCurrentLocale("vi");
    cleanup();
    vi.clearAllMocks();
  });

  it("renders KPIs, detailed charts, credit breakdown, and downloads CSV/PDF for ENTERPRISE", async () => {
    getAnalyticsMock.mockResolvedValue(makeAnalytics());
    downloadAnalyticsMock.mockResolvedValue(new Blob(["ok"], { type: "text/csv" }));

    render(<SessionAnalyticsPanel roomId="rm_an_1" roomCode="849-201" />);

    expect(await screen.findByText("Đỉnh người nghe")).toBeInTheDocument();
    expect(screen.getAllByText("14").length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText("9.5")).toBeInTheDocument();
    expect(screen.getByText("02:00")).toBeInTheDocument();
    expect(screen.getByText("Số người nghe theo thời gian")).toBeInTheDocument();
    expect(screen.getByText("Phân bố ngôn ngữ người nghe")).toBeInTheDocument();
    expect(screen.getByText("Bóc tách Credit tiêu thụ")).toBeInTheDocument();
    expect(screen.getByText("250 / 200")).toBeInTheDocument();

    const csvButton = screen.getByRole("button", { name: "Xuất CSV" });
    const pdfButton = screen.getByRole("button", { name: "Xuất PDF" });

    fireEvent.click(csvButton);
    await waitFor(() =>
      expect(saveBlobMock).toHaveBeenCalledWith(expect.any(Blob), "session-analytics-849-201.csv")
    );
    expect(downloadAnalyticsMock).toHaveBeenCalledWith("rm_an_1", "csv");
    await waitFor(() => expect(pdfButton).toBeEnabled());

    fireEvent.click(pdfButton);
    await waitFor(() =>
      expect(saveBlobMock).toHaveBeenCalledWith(expect.any(Blob), "session-analytics-849-201.pdf")
    );
    expect(downloadAnalyticsMock).toHaveBeenCalledWith("rm_an_1", "pdf");
    await waitFor(() => expect(pdfButton).toBeEnabled());
  });

  it("shows upgrade CTA and locked export links for BASIC tier while keeping credit breakdown", async () => {
    getAnalyticsMock.mockResolvedValue(
      makeAnalytics({
        analyticsLevel: "BASIC",
        hasDetailedAnalytics: false,
        canExportCsv: false,
        canExportPdf: false,
        timeline: [],
        languageDistribution: [],
      })
    );

    render(<SessionAnalyticsPanel roomId="rm_an_1" />);

    expect(await screen.findByText("Mở khóa phân tích người nghe chi tiết")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Xem gói dịch vụ" })).toHaveAttribute(
      "href",
      "/dashboard/billing"
    );
    expect(screen.getByRole("link", { name: "Xuất CSV" })).toHaveAttribute(
      "href",
      "/dashboard/billing"
    );
    expect(screen.getByRole("link", { name: "Xuất PDF" })).toHaveAttribute(
      "href",
      "/dashboard/billing"
    );
    expect(screen.getByText("Bóc tách Credit tiêu thụ")).toBeInTheDocument();
  });

  it("shows error alert with retry and surfaces export errors cleanly", async () => {
    getAnalyticsMock
      .mockRejectedValueOnce(new Error("network down"))
      .mockResolvedValueOnce(makeAnalytics({ canExportPdf: false }));
    downloadAnalyticsMock.mockRejectedValueOnce(new Error("download failed"));

    render(<SessionAnalyticsPanel roomId="rm_an_1" />);

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể tải dữ liệu phân tích phiên."
    );
    fireEvent.click(screen.getByRole("button", { name: "Thử lại" }));

    expect(await screen.findByText("Số người nghe theo thời gian")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Xuất CSV" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Không thể tải báo cáo phân tích."
    );
  });

  it("does not refetch when locale toggles and resets when roomId changes", async () => {
    getAnalyticsMock
      .mockResolvedValueOnce(makeAnalytics({ roomId: "rm_1", peakListeners: 14 }))
      .mockResolvedValueOnce(makeAnalytics({ roomId: "rm_2", peakListeners: 28 }));

    const { rerender } = render(
      <I18nProvider>
        <SessionAnalyticsPanel roomId="rm_1" />
      </I18nProvider>
    );
    expect(await screen.findByText("Đỉnh người nghe")).toBeInTheDocument();
    expect(getAnalyticsMock).toHaveBeenCalledTimes(1);

    act(() => {
      setCurrentLocale("en");
    });
    expect(await screen.findByText("Peak listeners")).toBeInTheDocument();
    expect(getAnalyticsMock).toHaveBeenCalledTimes(1);

    rerender(
      <I18nProvider>
        <SessionAnalyticsPanel roomId="rm_2" />
      </I18nProvider>
    );
    await waitFor(() => expect(getAnalyticsMock).toHaveBeenCalledWith("rm_2"));
    expect(await screen.findByText("Peak listeners")).toBeInTheDocument();
    expect(screen.getAllByText("28").length).toBeGreaterThanOrEqual(1);
  });
});
