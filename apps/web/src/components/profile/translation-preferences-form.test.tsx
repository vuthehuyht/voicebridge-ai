import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { TranslationPreferencesForm } from "./translation-preferences-form";
import { saveAuthSession } from "@/lib/auth-storage";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import type { UserMe } from "@/lib/user-api";

const sampleUserMe: UserMe = {
  id: "user-1",
  email: "host@example.com",
  role: "HOST",
  status: "ACTIVE",
  fullName: "Nguyen Van A",
  phoneNumber: null,
  bio: null,
  avatarUrl: null,
  timezone: "Asia/Ho_Chi_Minh",
  defaultSourceLang: "vi-VN",
  defaultTargetLangs: ["en-US"],
  companyName: null,
  taxCode: null,
  companyAddress: null,
  preferences: { vadSensitivity: "medium", subtitleMode: "bilingual" },
  wallet: null,
};

describe("TranslationPreferencesForm", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    saveAuthSession(
      {
        tokens: {
          accessToken: "valid-token",
          idToken: "id-token",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("renders initial source/target language and VAD/subtitle selections", () => {
    render(
      <TranslationPreferencesForm user={sampleUserMe} onUpdated={vi.fn()} />
    );

    expect(screen.getByLabelText("Ngôn ngữ nguồn mặc định")).toHaveValue(
      "vi-VN"
    );
    expect(
      screen.getByRole("button", { name: "English - US (en-US)" })
    ).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByLabelText(/Độ nhạy nhận diện giọng nói/)).toHaveValue(
      "medium"
    );
    expect(screen.getByLabelText("Hiển thị phụ đề")).toHaveValue("bilingual");
  });

  it("shows a client-side validation error when no target language remains selected", () => {
    render(
      <TranslationPreferencesForm user={sampleUserMe} onUpdated={vi.fn()} />
    );

    fireEvent.click(
      screen.getByRole("button", { name: "English - US (en-US)" })
    );
    fireEvent.click(screen.getByRole("button", { name: /Lưu cài đặt dịch/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      /Vui lòng chọn ít nhất 1 ngôn ngữ đích/i
    );
  });

  it("submits PATCH /api/v1/users/me/preferences and calls onUpdated on success", async () => {
    const onUpdated = vi.fn();
    const updatedUser: UserMe = {
      ...sampleUserMe,
      defaultTargetLangs: ["en-US", "ja-JP"],
    };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(updatedUser), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(
      <TranslationPreferencesForm user={sampleUserMe} onUpdated={onUpdated} />
    );

    fireEvent.click(screen.getByRole("button", { name: "日本語 (ja-JP)" }));
    fireEvent.click(screen.getByRole("button", { name: /Lưu cài đặt dịch/i }));

    await waitFor(() => {
      expect(
        screen.getByText("Đã lưu cấu hình dịch thuật mặc định.")
      ).toBeInTheDocument();
    });
    expect(onUpdated).toHaveBeenCalledWith(updatedUser);
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/users/me/preferences",
      expect.objectContaining({ method: "PATCH" })
    );
  });

  it("surfaces a server error message when the API call fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "VALIDATION_ERROR", message: "Dữ liệu không hợp lệ." },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <TranslationPreferencesForm user={sampleUserMe} onUpdated={vi.fn()} />
    );

    fireEvent.click(screen.getByRole("button", { name: /Lưu cài đặt dịch/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Dữ liệu nhập vào chưa hợp lệ. Vui lòng kiểm tra lại."
    );
  });

  it("renders English labels and Vietnamese (vi-VN) option when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <TranslationPreferencesForm user={sampleUserMe} onUpdated={vi.fn()} />
      </I18nProvider>
    );

    expect(screen.getByText("Default translation preferences")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Vietnamese (vi-VN)" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Save preferences" })).toBeInTheDocument();
  });
});
