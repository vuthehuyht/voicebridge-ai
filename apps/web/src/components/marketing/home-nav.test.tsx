import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeNav } from "./home-nav";

describe("HomeNav", () => {
  it("links to every landing section and to the auth pages", () => {
    render(<HomeNav />);
    expect(screen.getByRole("link", { name: "Tình huống sử dụng" })).toHaveAttribute("href", "#use");
    expect(screen.getByRole("link", { name: "Tính năng" })).toHaveAttribute("href", "#feat");
    expect(screen.getByRole("link", { name: "Bảng giá" })).toHaveAttribute("href", "#price");
    expect(screen.getByRole("link", { name: "Câu hỏi" })).toHaveAttribute("href", "#faq");
    expect(screen.getByRole("link", { name: "Đăng nhập" })).toHaveAttribute("href", "/login");
    expect(screen.getByRole("link", { name: /Dùng thử miễn phí/ })).toHaveAttribute("href", "/register");
  });

  it("labels the section nav and keeps it rendered on small screens", () => {
    render(<HomeNav />);
    const nav = screen.getByRole("navigation", { name: "Các phần của trang" });
    expect(nav.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(nav.className).toContain("overflow-x-auto");
  });
});
