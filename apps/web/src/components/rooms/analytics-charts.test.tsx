import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { LanguageDistributionChart, ListenerTimelineChart } from "./analytics-charts";

describe("ListenerTimelineChart", () => {
  it("renders empty message when timeline has no points", () => {
    render(<ListenerTimelineChart timeline={[]} peakListeners={0} />);
    expect(screen.getByText("Số người nghe theo thời gian")).toBeInTheDocument();
    expect(screen.getByText("Chưa có dữ liệu chuỗi thời gian cho phiên này.")).toBeInTheDocument();
  });

  it("renders accessible SVG chart with peak label and elapsed axis", () => {
    render(
      <ListenerTimelineChart
        peakListeners={12}
        timeline={[
          {
            intervalIndex: 1,
            startTime: "2026-12-11T10:00:00Z",
            endTime: "2026-12-11T10:00:15Z",
            elapsedSeconds: 0,
            durationSeconds: "15.00",
            peakListeners: 4,
            avgListeners: 3.0,
            listenerSeconds: 45,
            creditsDeducted: "1.00",
          },
          {
            intervalIndex: 2,
            startTime: "2026-12-11T10:00:15Z",
            endTime: "2026-12-11T10:00:30Z",
            elapsedSeconds: 75,
            durationSeconds: "15.00",
            peakListeners: 12,
            avgListeners: 10.0,
            listenerSeconds: 150,
            creditsDeducted: "2.00",
          },
        ]}
      />
    );

    expect(screen.getByRole("img", { name: "Biểu đồ số người nghe theo thời gian" })).toBeInTheDocument();
    expect(screen.getByText("Đỉnh người nghe: 12")).toBeInTheDocument();
    expect(screen.getByText("00:00")).toBeInTheDocument();
    expect(screen.getByText("01:15")).toBeInTheDocument();
  });

  it("downsamples long timelines to at most 60 SVG points while preserving peak", () => {
    const longTimeline = Array.from({ length: 150 }, (_, idx) => ({
      intervalIndex: idx + 1,
      startTime: "2026-12-11T10:00:00Z",
      endTime: "2026-12-11T10:00:15Z",
      elapsedSeconds: idx * 15,
      durationSeconds: "15.00",
      peakListeners: idx === 77 ? 42 : (idx % 10) + 1,
      avgListeners: 5.0,
      listenerSeconds: 75,
      creditsDeducted: "1.00",
    }));

    const { container } = render(
      <ListenerTimelineChart timeline={longTimeline} peakListeners={42} />
    );
    expect(container.querySelectorAll("circle").length).toBe(60);
    expect(screen.getByText("Đỉnh người nghe: 42")).toBeInTheDocument();
  });
});

describe("LanguageDistributionChart", () => {
  it("renders empty message when distribution is empty", () => {
    render(<LanguageDistributionChart items={[]} />);
    expect(screen.getByText("Chưa có dữ liệu phân bố ngôn ngữ cho phiên này.")).toBeInTheDocument();
  });

  it("renders language bars with share percentage and listener minutes", () => {
    render(
      <LanguageDistributionChart
        items={[
          { languageCode: "en-US", listenerSeconds: 120, sharePercent: 66.7 },
          { languageCode: "ja-JP", listenerSeconds: 60, sharePercent: 33.3 },
        ]}
      />
    );

    expect(screen.getByText("en-US")).toBeInTheDocument();
    expect(screen.getByText(/66\.7%/)).toBeInTheDocument();
    expect(screen.getByText(/2\.0 người-phút/)).toBeInTheDocument();
    expect(screen.getByText("ja-JP")).toBeInTheDocument();
    expect(screen.getByText(/33\.3%/)).toBeInTheDocument();
  });
});
