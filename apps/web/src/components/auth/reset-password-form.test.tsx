import { render, screen, fireEvent, waitFor } from "@testing-library/react";
import { afterEach, describe, it, expect, vi } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { ResetPasswordForm } from "./reset-password-form";

describe("ResetPasswordForm component", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
  it("renders OTP input, password fields and submit button", () => {
    render(<ResetPasswordForm />);
    expect(screen.getByText(/Mã xác thực OTP \(6 số\)/i)).toBeInTheDocument();
    expect(screen.getByLabelText(/^Mật khẩu mới/i)).toBeInTheDocument();
    expect(
      screen.getByLabelText(/Xác nhận lại mật khẩu mới/i)
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Lưu Mật khẩu & Đăng nhập ngay/i })
    ).toBeInTheDocument();
  });

  it("shows error messages when submitting empty form", async () => {
    render(<ResetPasswordForm />);
    const submitBtn = screen.getByRole("button", {
      name: /Lưu Mật khẩu & Đăng nhập ngay/i,
    });

    fireEvent.click(submitBtn);

    expect(
      await screen.findByText(/Vui lòng nhập đầy đủ mã OTP 6 số/i)
    ).toBeInTheDocument();
    expect(screen.getByText(/Vui lòng nhập mật khẩu mới/i)).toBeInTheDocument();
  });

  it("shows error when password is less than 8 characters", async () => {
    render(<ResetPasswordForm />);
    // Type 6 digits in OTP
    const firstOtpInput = screen.getByLabelText("Mã OTP số 1");
    fireEvent.paste(firstOtpInput, {
      clipboardData: { getData: () => "123456" },
    });

    const passwordInput = screen.getByLabelText(/^Mật khẩu mới/i);
    fireEvent.change(passwordInput, { target: { value: "12345" } });

    const submitBtn = screen.getByRole("button", {
      name: /Lưu Mật khẩu & Đăng nhập ngay/i,
    });
    fireEvent.click(submitBtn);

    expect(
      await screen.findByText(/Mật khẩu phải có ít nhất 8 ký tự/i)
    ).toBeInTheDocument();
  });

  it("shows error when confirmation password does not match", async () => {
    render(<ResetPasswordForm />);
    const firstOtpInput = screen.getByLabelText("Mã OTP số 1");
    fireEvent.paste(firstOtpInput, {
      clipboardData: { getData: () => "123456" },
    });

    fireEvent.change(screen.getByLabelText(/^Mật khẩu mới/i), {
      target: { value: "StrongPass123!" },
    });
    fireEvent.change(screen.getByLabelText(/Xác nhận lại mật khẩu mới/i), {
      target: { value: "DifferentPass123!" },
    });

    const submitBtn = screen.getByRole("button", {
      name: /Lưu Mật khẩu & Đăng nhập ngay/i,
    });
    fireEvent.click(submitBtn);

    expect(
      await screen.findByText(/Mật khẩu xác nhận không khớp/i)
    ).toBeInTheDocument();
  });

  it("calls onSubmitSuccess callback with otp and new password", async () => {
    const handleSuccess = vi.fn();
    render(<ResetPasswordForm onSubmitSuccess={handleSuccess} />);

    const firstOtpInput = screen.getByLabelText("Mã OTP số 1");
    fireEvent.paste(firstOtpInput, {
      clipboardData: { getData: () => "849201" },
    });

    fireEvent.change(screen.getByLabelText(/^Mật khẩu mới/i), {
      target: { value: "NewStrongPass@2026" },
    });
    fireEvent.change(screen.getByLabelText(/Xác nhận lại mật khẩu mới/i), {
      target: { value: "NewStrongPass@2026" },
    });

    const submitBtn = screen.getByRole("button", {
      name: /Lưu Mật khẩu & Đăng nhập ngay/i,
    });
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(handleSuccess).toHaveBeenCalledWith({
        otp: "849201",
        password: "NewStrongPass@2026",
      });
    });
  });

  it("shows error when password lacks complexity requirements", async () => {
    render(<ResetPasswordForm />);
    const firstOtpInput = screen.getByLabelText("Mã OTP số 1");
    fireEvent.paste(firstOtpInput, {
      clipboardData: { getData: () => "123456" },
    });

    fireEvent.change(screen.getByLabelText(/^Mật khẩu mới/i), {
      target: { value: "weakpassword123" },
    });
    fireEvent.change(screen.getByLabelText(/Xác nhận lại mật khẩu mới/i), {
      target: { value: "weakpassword123" },
    });

    fireEvent.click(
      screen.getByRole("button", { name: /Lưu Mật khẩu & Đăng nhập ngay/i })
    );

    expect(
      await screen.findByText(/chữ hoa, chữ thường, chữ số và ký tự đặc biệt/i)
    ).toBeInTheDocument();
  });

  it("renders serverError and infoBanner when provided", () => {
    render(
      <ResetPasswordForm
        serverError="Mã OTP không đúng hoặc đã hết hạn."
        infoBanner="Mã OTP mới đã được gửi."
      />
    );
    expect(screen.getByRole("alert")).toHaveTextContent(
      "Mã OTP không đúng hoặc đã hết hạn."
    );
    expect(screen.getByRole("status")).toHaveTextContent(
      "Mã OTP mới đã được gửi."
    );
  });

  it("renders English labels and validation errors when locale is en", async () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <ResetPasswordForm />
      </I18nProvider>
    );

    expect(screen.getByRole("heading", { name: "Set a new password" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Save password & sign in/i }));
    expect(await screen.findByText("Please enter the full 6-digit OTP code")).toBeInTheDocument();
    expect(screen.getByText("Please enter a new password")).toBeInTheDocument();
  });
});
