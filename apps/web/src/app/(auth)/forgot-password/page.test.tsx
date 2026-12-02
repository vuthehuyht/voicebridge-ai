import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import ForgotPasswordPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

describe("ForgotPasswordPage (/forgot-password)", () => {
  it("renders the security brand hero and the forgot-password form", () => {
    render(<ForgotPasswordPage />);

    expect(
      screen.getByText("Bảo mật tài khoản Host")
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Quên mật khẩu?" })
    ).toBeInTheDocument();
    expect(screen.getByText("support@voicebridgeai.com")).toBeInTheDocument();
  });
});
