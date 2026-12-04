import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import RealtimeTranslationProductPage from "./page";

describe("RealtimeTranslationProductPage (/products/realtime-translation)", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders the title and the Broadcast sample segments translated into Vietnamese by default", () => {
    render(<RealtimeTranslationProductPage />);

    expect(
      screen.getByRole("heading", {
        name: "Phiên dịch hội thoại 1-on-1 & hội thảo đa ngôn ngữ",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByText(
        "Chào mừng mọi người đến với Hội nghị Kiến trúc Đám mây APAC 2026."
      )
    ).toBeInTheDocument();
  });

  it("switches to 1-on-1 mode segments when that tab is selected", () => {
    render(<RealtimeTranslationProductPage />);

    fireEvent.click(screen.getByRole("button", { name: /1-on-1 song công/i }));

    expect(screen.getByText("Mr. Tanaka (日本語)")).toBeInTheDocument();
    expect(
      screen.getByText(
        "Tôi đã rõ. Chúng tôi sẽ gửi tài liệu đặc tả cuối cùng trước thứ Ba tuần tới."
      )
    ).toBeInTheDocument();
  });

  it("re-translates the visible segment when a different target language is selected", () => {
    render(<RealtimeTranslationProductPage />);

    fireEvent.click(screen.getByRole("button", { name: "日本語 (JA)" }));

    expect(
      screen.getByText(
        "2026年APACクラウドアーキテクチャサミットへようこそ。"
      )
    ).toBeInTheDocument();
  });

  it("toggles the TTS indicator label when the speaker button is clicked", () => {
    render(<RealtimeTranslationProductPage />);

    expect(screen.getByText("Loa TTS: BẬT")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Loa TTS: BẬT/i }));

    expect(screen.getByText("Chỉ phụ đề (0 Cr TTS)")).toBeInTheDocument();
  });

  it("renders English heading and TTS toggle label when locale is set to en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <RealtimeTranslationProductPage />
      </I18nProvider>
    );

    expect(
      screen.getByRole("heading", {
        name: "1-on-1 conversations & multilingual conference translation",
      })
    ).toBeInTheDocument();
    expect(screen.getByText("TTS Audio: ON")).toBeInTheDocument();
  });
});
