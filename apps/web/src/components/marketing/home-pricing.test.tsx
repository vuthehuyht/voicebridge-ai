import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { HomePricing } from "./home-pricing";

describe("HomePricing", () => {
  it("shows the four plans with prices matching the plan seeds", () => {
    const { container } = render(<HomePricing />);
    expect(container.querySelector("section#price")).not.toBeNull();
    const cards = screen.getAllByRole("article");
    expect(cards.map((c) => within(c).getByRole("heading", { level: 3 }).textContent)).toEqual([
      "Free",
      "Pro",
      "Business",
      "Enterprise",
    ]);
    expect(cards.map((c) => within(c).getByTestId("plan-price").textContent)).toEqual([
      "$0",
      "$19/tháng",
      "$59/tháng",
      "$199/tháng",
    ]);
    expect(within(cards[1]).getByText("Phổ biến nhất")).toBeInTheDocument();
  });

  it("states the key limits of each plan", () => {
    render(<HomePricing />);
    for (const text of [
      "Phiên tối đa 15 phút",
      "1.800 Credit mỗi tháng",
      "Tới 300 người nghe",
      "Lưu biên bản 90 ngày",
      "Tới 1.000 người nghe",
      "10 ngôn ngữ cùng lúc",
      "Lưu biên bản 365 ngày",
    ]) {
      expect(screen.getByText(text)).toBeInTheDocument();
    }
  });

  it("tells Free users their Credits are a one-time 30-day trial", () => {
    render(<HomePricing />);
    const free = screen.getAllByRole("article")[0];
    expect(within(free).getByText("200 Credit dùng thử (1 lần, hạn 30 ngày)")).toBeInTheDocument();
    expect(within(free).getAllByRole("listitem")).toHaveLength(4);
  });

  it("sends every plan CTA to /register and the comparison link to /pricing", () => {
    render(<HomePricing />);
    for (const card of screen.getAllByRole("article")) {
      expect(within(card).getByRole("link")).toHaveAttribute("href", "/register");
    }
    expect(screen.getByRole("link", { name: /bảng so sánh đầy đủ/ })).toHaveAttribute("href", "/pricing");
    expect(document.body.textContent).not.toMatch(/cabin|logo/i);
  });
});
