"use client";

import React from "react";
import { roomsMessages } from "@/lib/i18n/messages/rooms";
import { useDomainTranslator } from "@/lib/i18n/provider";
import type { AnalyticsTimelinePoint, LanguageDistributionItem } from "@/lib/room-api";
import { formatSessionElapsed } from "@/lib/transcript-time";

interface ListenerTimelineChartProps {
  timeline: AnalyticsTimelinePoint[];
  peakListeners: number;
}

const CHART_WIDTH = 640;
const CHART_HEIGHT = 180;
const PAD_LEFT = 36;
const PAD_RIGHT = 16;
const PAD_TOP = 16;
const PAD_BOTTOM = 28;
const MAX_TIMELINE_POINTS = 60;

/** Bucket long timelines to at most maxPoints SVG points using max(peakListeners) per bucket. */
export function downsampleTimelinePoints(
  timeline: AnalyticsTimelinePoint[],
  maxPoints: number = MAX_TIMELINE_POINTS
): AnalyticsTimelinePoint[] {
  if (timeline.length <= maxPoints) {
    return timeline;
  }
  const buckets: AnalyticsTimelinePoint[] = [];
  const total = timeline.length;
  for (let idx = 0; idx < maxPoints; idx++) {
    const start = Math.floor((idx * total) / maxPoints);
    const end = Math.max(start + 1, Math.floor(((idx + 1) * total) / maxPoints));
    let best = timeline[start];
    for (let j = start + 1; j < end; j++) {
      if (timeline[j].peakListeners > best.peakListeners) {
        best = timeline[j];
      }
    }
    buckets.push(best);
  }
  return buckets;
}

/** Responsive SVG area/line chart of concurrent listeners across flush intervals. */
export function ListenerTimelineChart({
  timeline,
  peakListeners,
}: ListenerTimelineChartProps) {
  const t = useDomainTranslator(roomsMessages);

  if (timeline.length === 0) {
    return (
      <div className="rounded-xl border border-border bg-card p-4">
        <h3 className="text-sm font-bold text-foreground">{t("analytics.timelineTitle")}</h3>
        <p className="mt-3 text-xs text-muted-foreground">{t("analytics.timelineEmpty")}</p>
      </div>
    );
  }

  const sampled = downsampleTimelinePoints(timeline);
  const plotW = CHART_WIDTH - PAD_LEFT - PAD_RIGHT;
  const plotH = CHART_HEIGHT - PAD_TOP - PAD_BOTTOM;
  const maxPeak = Math.max(
    1,
    peakListeners,
    ...sampled.map((point) => point.peakListeners)
  );

  const coords = sampled.map((point, index) => {
    const x =
      sampled.length === 1
        ? PAD_LEFT + plotW / 2
        : PAD_LEFT + (index / (sampled.length - 1)) * plotW;
    const y = PAD_TOP + plotH - (point.peakListeners / maxPeak) * plotH;
    return { x, y, point };
  });

  const linePoints = coords.map((c) => `${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ");
  const baselineY = PAD_TOP + plotH;
  const areaPath =
    coords.length === 1
      ? ""
      : `M ${coords[0].x.toFixed(1)},${baselineY} ` +
        coords.map((c) => `L ${c.x.toFixed(1)},${c.y.toFixed(1)}`).join(" ") +
        ` L ${coords[coords.length - 1].x.toFixed(1)},${baselineY} Z`;

  const peakCoord = coords.reduce((best, cur) =>
    cur.point.peakListeners > best.point.peakListeners ? cur : best
  );

  const startLabel = formatSessionElapsed(timeline[0].elapsedSeconds * 1000) ?? "00:00";
  const endLabel =
    formatSessionElapsed(timeline[timeline.length - 1].elapsedSeconds * 1000) ?? "00:00";

  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-bold text-foreground">{t("analytics.timelineTitle")}</h3>
        <span className="text-xs font-semibold tabular-nums text-indigo-600">
          {t("analytics.kpiPeak")}: {peakListeners}
        </span>
      </div>

      <div className="mt-3 w-full">
        <svg
          viewBox={`0 0 ${CHART_WIDTH} ${CHART_HEIGHT}`}
          role="img"
          aria-label={t("analytics.timelineAria")}
          className="h-44 w-full overflow-visible"
        >
          <line
            x1={PAD_LEFT}
            y1={PAD_TOP}
            x2={PAD_LEFT}
            y2={baselineY}
            className="stroke-border"
            strokeWidth="1"
          />
          <line
            x1={PAD_LEFT}
            y1={baselineY}
            x2={CHART_WIDTH - PAD_RIGHT}
            y2={baselineY}
            className="stroke-border"
            strokeWidth="1"
          />
          <text
            x={PAD_LEFT - 6}
            y={PAD_TOP + 4}
            textAnchor="end"
            className="fill-muted-foreground text-[10px]"
          >
            {maxPeak}
          </text>
          <text
            x={PAD_LEFT - 6}
            y={baselineY}
            textAnchor="end"
            className="fill-muted-foreground text-[10px]"
          >
            0
          </text>

          {areaPath && <path d={areaPath} className="fill-indigo-500/15" />}
          {coords.length > 1 && (
            <polyline
              fill="none"
              points={linePoints}
              className="stroke-indigo-600"
              strokeWidth="2.5"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          )}

          {coords.map((c) => (
            <circle
              key={c.point.intervalIndex}
              cx={c.x}
              cy={c.y}
              r={c.point.intervalIndex === peakCoord.point.intervalIndex ? 4.5 : 3}
              className={
                c.point.intervalIndex === peakCoord.point.intervalIndex
                  ? "fill-indigo-600 stroke-background"
                  : "fill-indigo-400"
              }
              strokeWidth={c.point.intervalIndex === peakCoord.point.intervalIndex ? 1.5 : 0}
            />
          ))}

          <text
            x={PAD_LEFT}
            y={CHART_HEIGHT - 6}
            textAnchor="start"
            className="fill-muted-foreground text-[10px]"
          >
            {startLabel}
          </text>
          <text
            x={CHART_WIDTH - PAD_RIGHT}
            y={CHART_HEIGHT - 6}
            textAnchor="end"
            className="fill-muted-foreground text-[10px]"
          >
            {endLabel}
          </text>
        </svg>
      </div>
    </div>
  );
}

interface LanguageDistributionChartProps {
  items: LanguageDistributionItem[];
}

/** Horizontal distribution bars for listener preferred languages. */
export function LanguageDistributionChart({ items }: LanguageDistributionChartProps) {
  const t = useDomainTranslator(roomsMessages);

  return (
    <div className="rounded-xl border border-border bg-card p-4">
      <h3 className="text-sm font-bold text-foreground">{t("analytics.languagesTitle")}</h3>
      {items.length === 0 ? (
        <p className="mt-3 text-xs text-muted-foreground">{t("analytics.languagesEmpty")}</p>
      ) : (
        <ul className="mt-3 space-y-3">
          {items.map((item) => {
            const widthPct = Math.max(2, Math.min(100, item.sharePercent));
            const listenerMinutes = (item.listenerSeconds / 60).toFixed(1);
            return (
              <li key={item.languageCode} className="space-y-1">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-semibold text-foreground">{item.languageCode}</span>
                  <span className="tabular-nums text-muted-foreground">
                    {item.sharePercent.toFixed(1)}% ·{" "}
                    {t("analytics.listenerMinutes", { minutes: listenerMinutes })}
                  </span>
                </div>
                <div className="h-2 w-full overflow-hidden rounded-full bg-muted">
                  <div
                    className="h-full rounded-full bg-indigo-600 transition-all"
                    style={{ width: `${widthPct}%` }}
                  />
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
