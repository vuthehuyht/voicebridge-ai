import React from "react";
import { describe, expect, it, vi } from "vitest";
import { render, screen } from "@testing-library/react";
import LoginPage from "./page";

const mockSearchParams = new URLSearchParams();

vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: vi.fn() }),
  useSearchParams: () => mockSearchParams,
}));

describe("LoginPage (/login)", () => {
  it("renders the audio tech hero and the login form", () => {
    render(<LoginPage />);

    expect(
      screen.getByRole("heading", {
        name: "Xóa bỏ rào cản ngôn ngữ với tốc độ dưới 500ms",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("heading", { name: "Chào mừng trở lại" })
    ).toBeInTheDocument();
  });
});
