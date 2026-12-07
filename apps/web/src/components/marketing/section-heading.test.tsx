import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { SectionHeading } from "./section-heading";

describe("SectionHeading", () => {
  it("renders the eyebrow, an h2 title and the optional lead", () => {
    const { rerender } = render(<SectionHeading eyebrow="Tag" title="Title" lead="Lead text" />);
    expect(screen.getByText("Tag")).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: "Title" })).toBeInTheDocument();
    expect(screen.getByText("Lead text")).toBeInTheDocument();
    rerender(<SectionHeading eyebrow="Tag" title="Title" />);
    expect(screen.queryByText("Lead text")).toBeNull();
  });
});
