import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import ResetPasswordPage from "./page";

let mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("ResetPasswordPage (/reset-password)", () => {
  it("renders the reset-password form when an email query param is present", () => {
    mockSearchParams = new URLSearchParams("email=host@example.com");

    render(<ResetPasswordPage />);

    expect(
      screen.getByRole("heading", { name: "Đặt lại mật khẩu mới" })
    ).toBeInTheDocument();
  });

  it("renders a missing-email fallback with a link back to /forgot-password", () => {
    mockSearchParams = new URLSearchParams();

    render(<ResetPasswordPage />);

    expect(screen.getByText("Thiếu thông tin email")).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "Quay lại Quên mật khẩu" })
    ).toHaveAttribute("href", "/forgot-password");
  });
});
