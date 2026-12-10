import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { LiveTranscriptFeed, type LiveTranscriptSegment } from "./live-transcript-feed";

function makeSegment(overrides: Partial<LiveTranscriptSegment> = {}): LiveTranscriptSegment {
  return {
    segmentId: "seg_1",
    seqStart: 1,
    isFinal: true,
    sourceLang: "vi-VN",
    sourceText: "Xin chào mọi người",
    targetLang: "en-US",
    translatedText: "Hello everyone",
    ...overrides,
  };
}

const BASE_PROPS = {
  sourceLang: "vi-VN",
  targetLangs: ["en-US", "ja-JP"],
  selectedLang: "en-US",
  roomStatus: "ACTIVE",
};

describe("LiveTranscriptFeed (50/50 split-screen)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders source pane before target pane side-by-side with source and translated text", () => {
    render(<LiveTranscriptFeed {...BASE_PROPS} segments={[makeSegment()]} />);

    const sourcePane = screen.getByTestId("source-pane");
    const targetPane = screen.getByTestId("target-pane");
    const sourceSeg = screen.getByTestId("segment-source");
    const targetSeg = screen.getByTestId("segment-target");

    expect(sourceSeg).toHaveTextContent("Xin chào mọi người");
    expect(targetSeg).toHaveTextContent("Hello everyone");
    expect(
      sourcePane.compareDocumentPosition(targetPane) & Node.DOCUMENT_POSITION_FOLLOWING
    ).toBeTruthy();
  });

  it("tags backfilled segments in both panes and leaves live ones untagged", () => {
    render(
      <LiveTranscriptFeed
        {...BASE_PROPS}
        segments={[
          makeSegment(),
          makeSegment({ segmentId: "seg_bf", seqStart: 2, backfill: true }),
        ]}
      />
    );

    const tags = screen.getAllByTestId("segment-backfill-tag");
    expect(tags).toHaveLength(2);
    expect(tags[0]).toHaveTextContent("bổ sung");
    expect(screen.getAllByTestId("segment-source")[0]).not.toHaveTextContent("bổ sung");
  });

  it("shows the source immediately and a translating placeholder until MT arrives", () => {
    render(
      <LiveTranscriptFeed
        {...BASE_PROPS}
        segments={[makeSegment({ isFinal: false, translatedText: null })]}
      />
    );

    expect(screen.getByTestId("segment-source")).toHaveTextContent("Đang nói...");
    expect(screen.getByTestId("segment-target")).toHaveTextContent("Đang dịch...");
  });

  it("only shows segments of the selected target language, ordered by seqStart", () => {
    render(
      <LiveTranscriptFeed
        {...BASE_PROPS}
        segments={[
          makeSegment({ segmentId: "b", seqStart: 20, translatedText: "Second" }),
          makeSegment({ segmentId: "a", seqStart: 10, translatedText: "First" }),
          makeSegment({
            segmentId: "c",
            seqStart: 15,
            targetLang: "ja-JP",
            translatedText: "こんにちは",
          }),
        ]}
      />
    );

    const targets = screen.getAllByTestId("segment-target").map((el) => el.textContent);
    expect(targets).toHaveLength(2);
    expect(targets[0]).toContain("First");
    expect(targets[1]).toContain("Second");
    expect(screen.queryByText("こんにちは")).not.toBeInTheDocument();
  });

  it("switches target language via pills and hides source pane in target-only view", () => {
    const onSelectLang = vi.fn();
    render(
      <LiveTranscriptFeed
        {...BASE_PROPS}
        onSelectLang={onSelectLang}
        segments={[makeSegment()]}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "ja-JP" }));
    expect(onSelectLang).toHaveBeenCalledWith("ja-JP");

    fireEvent.click(screen.getByRole("button", { name: "Chỉ bản dịch" }));
    expect(screen.queryByTestId("source-pane")).not.toBeInTheDocument();
    expect(screen.getByTestId("segment-target")).toHaveTextContent("Hello everyone");
    expect(screen.getByRole("button", { name: "Song ngữ" })).toBeInTheDocument();
  });

  it("shows a status-specific empty state", () => {
    const { rerender } = render(
      <LiveTranscriptFeed {...BASE_PROPS} roomStatus="IDLE" segments={[]} />
    );
    expect(screen.getByTestId("transcript-empty")).toHaveTextContent(/sảnh chờ/i);

    rerender(<LiveTranscriptFeed {...BASE_PROPS} roomStatus="ACTIVE" segments={[]} />);
    expect(screen.getByTestId("transcript-empty")).toHaveTextContent(/lắng nghe/i);

    rerender(<LiveTranscriptFeed {...BASE_PROPS} roomStatus="ENDED" segments={[]} />);
    expect(screen.getByTestId("transcript-empty")).toHaveTextContent(/kết thúc/i);
  });

  it("shows source-only placeholder only when selectedLang lacks translation without duplicating", () => {
    render(
      <LiveTranscriptFeed
        {...BASE_PROPS}
        selectedLang="ja-JP"
        segments={[
          makeSegment({
            segmentId: "seg-1",
            targetLang: "",
            sourceText: "Xin chào",
            translatedText: null,
          }),
          makeSegment({
            segmentId: "seg-1",
            targetLang: "en-US",
            sourceText: "Xin chào",
            translatedText: "Hello",
          }),
          makeSegment({
            segmentId: "seg-2",
            targetLang: "",
            sourceText: "Tạm biệt",
            translatedText: null,
          }),
          makeSegment({
            segmentId: "seg-2",
            targetLang: "ja-JP",
            sourceText: "Tạm biệt",
            translatedText: "さようなら",
          }),
        ]}
      />
    );

    const sources = screen.getAllByTestId("segment-source").map((el) => el.textContent);
    expect(sources).toHaveLength(2);
    expect(sources[0]).toContain("Xin chào");
    expect(sources[1]).toContain("Tạm biệt");
    expect(screen.getByText("Đang dịch...")).toBeInTheDocument();
    expect(screen.getByText("さようなら")).toBeInTheDocument();
  });

  it("renders English headings, empty state, and segment badges when locale is en", () => {
    setCurrentLocale("en");
    const { rerender } = render(
      <I18nProvider>
        <LiveTranscriptFeed {...BASE_PROPS} roomStatus="IDLE" segments={[]} />
      </I18nProvider>
    );
    expect(
      screen.getAllByText("Room is in the lobby. Subtitles will appear once the Host starts.")
        .length
    ).toBeGreaterThan(0);

    rerender(
      <I18nProvider>
        <LiveTranscriptFeed
          {...BASE_PROPS}
          segments={[makeSegment({ isFinal: false, translatedText: null })]}
        />
      </I18nProvider>
    );
    expect(screen.getByText("Source Language")).toBeInTheDocument();
    expect(screen.getByText("Translation (Target)")).toBeInTheDocument();
    expect(screen.getByText("Speaking...")).toBeInTheDocument();
    expect(screen.getByText("Translating...")).toBeInTheDocument();
  });
});
