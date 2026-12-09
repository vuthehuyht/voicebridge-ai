import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeFaq } from "./home-faq";

describe("HomeFaq", () => {
  it("renders five collapsible questions with the first one open", () => {
    const { container } = render(<HomeFaq />);
    expect(container.querySelector("section#faq")).not.toBeNull();
    const items = container.querySelectorAll("details");
    expect(items).toHaveLength(5);
    expect(items[0]).toHaveAttribute("open");
    expect(items[1]).not.toHaveAttribute("open");
  });

  it("contains the finished answers with no draft placeholders", () => {
    render(<HomeFaq />);
    expect(screen.getByText(/13 ngôn ngữ/)).toBeInTheDocument();
    expect(screen.getByText(/600–700 Credit/)).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("[Cần");
  });
});
