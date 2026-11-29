import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import HomePage from "./page";

describe("HomePage (/)", () => {
  it("renders the hero headline and the top-nav auth/CTA links", () => {
    render(<HomePage />);

    expect(
      screen.getByRole("heading", {
        level: 1,
        name: /Dịch giọng nói thời gian thực cho mọi/,
      })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Đăng nhập" })).toHaveAttribute(
      "href",
      "/login"
    );
    expect(
      screen.getByRole("link", { name: /Dùng thử miễn phí/ })
    ).toHaveAttribute("href", "/register");
  });

  it("renders a link into every capability section (pricing, realtime, transcripts, vocabularies)", () => {
    render(<HomePage />);

    expect(
      screen.getByRole("link", { name: /Hội thoại 1-on-1/ })
    ).toHaveAttribute("href", "/products/realtime-translation");
    expect(
      screen.getByRole("link", { name: /4 gói cố định/ })
    ).toHaveAttribute("href", "/pricing");
    expect(
      screen.getByRole("link", { name: /Xuất phụ đề đa định dạng/ })
    ).toHaveAttribute("href", "/products/transcripts-ai-summary");
    expect(
      screen.getByRole("link", { name: /Chuẩn hóa tên thương hiệu/ })
    ).toHaveAttribute("href", "/products/custom-vocabularies");
  });
});
