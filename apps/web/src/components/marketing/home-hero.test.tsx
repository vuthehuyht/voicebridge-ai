import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeHero } from "./home-hero";

describe("HomeHero", () => {
  it("renders the headline, the 1-on-1 trial CTA and the how-it-works anchor", () => {
    render(<HomeHero />);
    expect(
      screen.getByRole("heading", { level: 1, name: /Bạn nói tiếng của bạn/ })
    ).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Thử miễn phí cuộc họp 1-1/ })).toHaveAttribute(
      "href",
      "/register"
    );
    expect(screen.getByRole("link", { name: "Xem cách hoạt động" })).toHaveAttribute(
      "href",
      "#use"
    );
  });

  it("states the Free plan limit and shows the plain-language stat strip", () => {
    render(<HomeHero />);
    expect(screen.getByText("Gói Free: tối đa 15 phút")).toBeInTheDocument();
    expect(screen.getByText("1.000")).toBeInTheDocument();
    expect(screen.getByText("Tức thì")).toBeInTheDocument();
    expect(document.body.textContent).not.toMatch(/\d+\s?ms\b/);
  });
});
