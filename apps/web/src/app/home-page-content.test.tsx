import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomePageContent } from "./home-page-content";

describe("HomePageContent", () => {
  it("renders the nav and every landing section in reading order inside one main landmark", () => {
    const { container } = render(<HomePageContent />);
    expect(screen.getByRole("banner")).toBeInTheDocument();
    const main = screen.getByRole("main");
    const ids = Array.from(main.querySelectorAll("section[id]"), (section) => section.id);
    expect(ids).toEqual(["use", "feat", "price", "faq"]);
    expect(container.querySelectorAll("h1")).toHaveLength(1);
  });
});
