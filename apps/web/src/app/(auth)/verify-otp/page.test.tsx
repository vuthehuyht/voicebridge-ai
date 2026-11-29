import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import VerifyOtpPage from "./page";

const mockSearchParams = new URLSearchParams("email=host@example.com");

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("VerifyOtpPage (/verify-otp)", () => {
  it("renders the audio tech hero (register variant) and the verify-otp form", () => {
    render(<VerifyOtpPage />);

    expect(
      screen.getByRole("heading", {
        name: "Bắt đầu tổ chức phiên dịch trong 30 giây",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Xác thực email của bạn" })
    ).toBeInTheDocument();
  });
});
