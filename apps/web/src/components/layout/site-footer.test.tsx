import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { SiteFooter } from "./site-footer";

describe("SiteFooter", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    resetLocaleStoreForTests();
  });

  it("renders brand info, product links, support contact, legal links, and copyright", () => {
    render(<SiteFooter />);

    expect(screen.getByText("VoiceBridge AI")).toBeInTheDocument();
    expect(screen.getByText("Sản phẩm")).toBeInTheDocument();
    expect(screen.getByText("Hỗ trợ")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Phiên dịch trực tiếp" })
    ).toHaveAttribute("href", "/products/realtime-translation");
    expect(
      screen.getByRole("link", { name: "Bảng giá & gói cước" })
    ).toHaveAttribute("href", "/pricing");
    expect(
      screen.getByRole("link", { name: "Biên bản & tóm tắt AI" })
    ).toHaveAttribute("href", "/products/transcripts-ai-summary");
    expect(
      document.querySelector('a[href="/products/custom-vocabularies"]')
    ).toBeNull();
    expect(screen.queryByText("Nền tảng")).toBeNull();
    expect(screen.queryByRole("link", { name: "Host Dashboard" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Khôi phục mật khẩu" })).toBeNull();
    expect(
      screen.getByRole("link", { name: /support@voicebridgeai\.com/i })
    ).toHaveAttribute("href", "mailto:support@voicebridgeai.com");
    expect(
      screen.getByRole("link", { name: "Trung tâm trợ giúp" })
    ).toHaveAttribute("href", "/help");
    expect(screen.queryByText(/Sắp ra mắt/)).toBeNull();
    expect(
      screen.getByRole("link", { name: "Điều khoản sử dụng" })
    ).toHaveAttribute("href", "/terms");
    expect(
      screen.getByRole("link", { name: "Chính sách bảo mật" })
    ).toHaveAttribute("href", "/privacy");
    expect(
      screen.getByText(/© 2026 VoiceBridge AI\. All rights reserved\./i)
    ).toBeInTheDocument();
  });

  it("describes the product in plain language without technical jargon", () => {
    render(<SiteFooter />);
    expect(
      screen.getByText(
        "Phiên dịch giọng nói trực tiếp cho hội thảo, cuộc họp và sự kiện. Người nghe chỉ cần quét mã QR."
      )
    ).toBeInTheDocument();
    expect(screen.getByText("Máy chủ tại Singapore · Trực tiếp")).toBeInTheDocument();
    expect(
      screen.getByText("Phụ đề và giọng đọc bản dịch · Tính cước minh bạch theo từng giây.")
    ).toBeInTheDocument();
    expect(screen.queryByText(/500ms|Transcribe|Speech-to-Speech|ap-southeast-1/)).toBeNull();
  });

  it("uses NEXT_PUBLIC_SUPPORT_EMAIL for the support contact link when set", () => {
    vi.stubEnv("NEXT_PUBLIC_SUPPORT_EMAIL", "support@dev.voicesbridgeai.shop");
    render(<SiteFooter />);
    expect(
      screen.getByRole("link", { name: /support@dev\.voicesbridgeai\.shop/i })
    ).toHaveAttribute("href", "mailto:support@dev.voicesbridgeai.shop");
  });

  it("switches footer copy to English when the LanguageSwitcher EN button is clicked", () => {
    render(
      <I18nProvider>
        <SiteFooter />
      </I18nProvider>
    );

    fireEvent.click(screen.getByRole("button", { name: "English" }));

    expect(screen.getByText("Product")).toBeInTheDocument();
    expect(screen.getByText("Support")).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Live Translation" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Privacy Policy" })).toBeInTheDocument();
  });
});
