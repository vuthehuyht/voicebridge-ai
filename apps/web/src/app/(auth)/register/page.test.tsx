import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import RegisterPage from "./page";

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
}));

describe("RegisterPage (/register)", () => {
  it("renders the audio tech hero (register variant) and the register form", () => {
    render(<RegisterPage />);

    expect(
      screen.getByRole("heading", {
        name: "Bắt đầu tổ chức phiên dịch trong 30 giây",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Tạo tài khoản mới" })
    ).toBeInTheDocument();
  });
});
