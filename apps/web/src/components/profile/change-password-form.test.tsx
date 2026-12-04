import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ChangePasswordForm } from "./change-password-form";
import { saveAuthSession } from "@/lib/auth-storage";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";

describe("ChangePasswordForm", () => {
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

  it("renders the current/new/confirm password fields and the submit button", () => {
    const onPasswordChanged = vi.fn();
    render(<ChangePasswordForm onPasswordChanged={onPasswordChanged} />);

    expect(screen.getByLabelText("Mật khẩu hiện tại")).toBeInTheDocument();
    expect(screen.getByLabelText("Mật khẩu mới")).toBeInTheDocument();
    expect(screen.getByLabelText("Xác nhận mật khẩu mới")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Đổi mật khẩu" })
    ).toBeInTheDocument();
  });

  it("shows a client-side validation error when the confirmation does not match", () => {
    const onPasswordChanged = vi.fn();
    render(<ChangePasswordForm onPasswordChanged={onPasswordChanged} />);

    fireEvent.change(screen.getByLabelText("Mật khẩu hiện tại"), {
      target: { value: "OldPassword1!" },
    });
    fireEvent.change(screen.getByLabelText("Mật khẩu mới"), {
      target: { value: "NewPassword2@" },
    });
    fireEvent.change(screen.getByLabelText("Xác nhận mật khẩu mới"), {
      target: { value: "Mismatch3#" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Đổi mật khẩu" }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      /Xác nhận mật khẩu mới không khớp/i
    );
  });

  it("submits POST /api/v1/users/me/change-password and shows a success message", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          status: "PASSWORD_CHANGED",
          message: "Password has been changed successfully.",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } }
      )
    );

    const onPasswordChanged = vi.fn();
    render(<ChangePasswordForm onPasswordChanged={onPasswordChanged} />);

    fireEvent.change(screen.getByLabelText("Mật khẩu hiện tại"), {
      target: { value: "OldPassword1!" },
    });
    fireEvent.change(screen.getByLabelText("Mật khẩu mới"), {
      target: { value: "NewPassword2@" },
    });
    fireEvent.change(screen.getByLabelText("Xác nhận mật khẩu mới"), {
      target: { value: "NewPassword2@" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Đổi mật khẩu" }));

    await waitFor(() => {
      expect(screen.getByText("Đã đổi mật khẩu thành công.")).toBeInTheDocument();
    });
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/users/me/change-password",
      expect.objectContaining({ method: "POST" })
    );
    expect(onPasswordChanged).toHaveBeenCalledTimes(1);
  });

  it("surfaces a specific error when the server rejects the current password (400)", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "INCORRECT_CURRENT_PASSWORD", message: "Current password is incorrect" },
        }),
        { status: 400, headers: { "Content-Type": "application/json" } }
      )
    );

    const onPasswordChanged = vi.fn();
    render(<ChangePasswordForm onPasswordChanged={onPasswordChanged} />);

    fireEvent.change(screen.getByLabelText("Mật khẩu hiện tại"), {
      target: { value: "WrongPassword1!" },
    });
    fireEvent.change(screen.getByLabelText("Mật khẩu mới"), {
      target: { value: "NewPassword2@" },
    });
    fireEvent.change(screen.getByLabelText("Xác nhận mật khẩu mới"), {
      target: { value: "NewPassword2@" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Đổi mật khẩu" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Mật khẩu hiện tại không chính xác."
    );
  });

  it("renders English labels and submit button when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <ChangePasswordForm />
      </I18nProvider>
    );

    expect(screen.getByLabelText("Current password")).toBeInTheDocument();
    expect(screen.getByLabelText("New password")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Change password" })).toBeInTheDocument();
  });
});
