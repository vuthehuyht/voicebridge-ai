import { render, screen } from "@testing-library/react";
import { afterEach, describe, it, expect } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { AudioTechHero } from "./audio-tech-hero";

describe("AudioTechHero component", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders default title and latency trust metrics", () => {
    render(<AudioTechHero />);
    expect(
      screen.getByText(/Xóa bỏ rào cản ngôn ngữ/i)
    ).toBeInTheDocument();
    expect(screen.getByText("< 500ms")).toBeInTheDocument();
    expect(screen.getByText("1,000+")).toBeInTheDocument();
    expect(screen.getByText("0 Cr Idle")).toBeInTheDocument();
  });

  it("renders audio stream simulation with VAD badge and speech chips", () => {
    render(<AudioTechHero />);
    expect(screen.getByText("VAD: SPEAKING")).toBeInTheDocument();
    expect(screen.getByText("[vi-VN]")).toBeInTheDocument();
    expect(screen.getByText("[ja-JP]")).toBeInTheDocument();
  });

  it("renders free trial offer card when showTrialCard is true", () => {
    render(
      <AudioTechHero
        showTrialCard={true}
        title="Bắt đầu tổ chức phiên dịch trong 30 giây"
      />
    );
    expect(
      screen.getByText("Bắt đầu tổ chức phiên dịch trong 30 giây")
    ).toBeInTheDocument();
    expect(
      screen.getByText(/Tặng 10 phút dịch thử nghiệm miễn phí/i)
    ).toBeInTheDocument();
  });

  it("renders English hero copy and [en-US] sample tag when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AudioTechHero />
      </I18nProvider>
    );
    expect(screen.getByText("Break language barriers under 500ms")).toBeInTheDocument();
    expect(screen.getByText("[en-US]")).toBeInTheDocument();
  });
});
