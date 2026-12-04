import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ProfileBasicForm } from "./profile-basic-form";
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
  phoneNumber: "+84901234567",
  bio: "Event host",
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

describe("ProfileBasicForm", () => {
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

  it("renders with initial values from the user prop", () => {
    render(<ProfileBasicForm user={sampleUserMe} onUpdated={vi.fn()} />);

    expect(screen.getByLabelText("Họ và tên")).toHaveValue("Nguyen Van A");
    expect(screen.getByLabelText("Số điện thoại (E.164)")).toHaveValue(
      "+84901234567"
    );
    expect(screen.getByLabelText("Giới thiệu ngắn")).toHaveValue("Event host");
  });

  it("shows a client-side validation error for an invalid phone number", () => {
    render(<ProfileBasicForm user={sampleUserMe} onUpdated={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Số điện thoại (E.164)"), {
      target: { value: "0901234567" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Lưu thông tin$/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(/chuẩn quốc tế E\.164/i);
  });

  it("submits PATCH /api/v1/users/me/profile and calls onUpdated on success", async () => {
    const onUpdated = vi.fn();
    const updatedUser: UserMe = { ...sampleUserMe, fullName: "Nguyen Van B" };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(updatedUser), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(<ProfileBasicForm user={sampleUserMe} onUpdated={onUpdated} />);

    fireEvent.change(screen.getByLabelText("Họ và tên"), {
      target: { value: "Nguyen Van B" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Lưu thông tin$/i }));

    await waitFor(() => {
      expect(screen.getByText("Đã lưu thông tin cá nhân.")).toBeInTheDocument();
    });
    expect(onUpdated).toHaveBeenCalledWith(updatedUser);
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/users/me/profile",
      expect.objectContaining({ method: "PATCH" })
    );
  });

  it("surfaces a server error message when the API call fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "VALIDATION_ERROR", message: "Tên không hợp lệ." },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } }
      )
    );

    render(<ProfileBasicForm user={sampleUserMe} onUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /^Lưu thông tin$/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Dữ liệu nhập vào chưa hợp lệ. Vui lòng kiểm tra lại."
    );
  });

  it("renders English labels and save button when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <ProfileBasicForm user={sampleUserMe} onUpdated={vi.fn()} />
      </I18nProvider>
    );

    expect(screen.getByText("Personal information")).toBeInTheDocument();
    expect(screen.getByLabelText("Full name")).toHaveValue("Nguyen Van A");
    expect(screen.getByRole("button", { name: "Save changes" })).toBeInTheDocument();
  });
});
