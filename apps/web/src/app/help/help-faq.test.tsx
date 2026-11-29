import React from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { HelpFaq } from "./help-faq";
import { FAQ_CATEGORIES } from "./help-faq-data";

describe("HelpFaq", () => {
  it("renders every category title and lists its questions collapsed by default", () => {
    render(<HelpFaq />);
    for (const category of FAQ_CATEGORIES) {
      expect(screen.getByText(category.title)).toBeInTheDocument();
    }
    const firstQuestion = FAQ_CATEGORIES[0].items[0];
    expect(screen.getByText(firstQuestion.question)).toBeInTheDocument();
    expect(screen.queryByText(firstQuestion.answer)).not.toBeInTheDocument();
  });

  it("expands an item's answer when its question is clicked", () => {
    render(<HelpFaq />);
    const firstQuestion = FAQ_CATEGORIES[0].items[0];
    fireEvent.click(screen.getByRole("button", { name: firstQuestion.question }));
    expect(screen.getByText(firstQuestion.answer)).toBeInTheDocument();
  });

  it("filters categories by search query, matching question or answer text case-insensitively", () => {
    render(<HelpFaq />);
    const target = FAQ_CATEGORIES.find((c) => c.id === "billing")!.items[0];
    const keyword = target.question.split(" ")[0];
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: keyword.toUpperCase() },
    });
    expect(screen.getByText(target.question)).toBeInTheDocument();
    const other = FAQ_CATEGORIES.find((c) => c.id === "security")!.items[0];
    expect(screen.queryByText(other.question)).toBeNull();
  });

  it("shows an empty state when no question or answer matches the search query", () => {
    render(<HelpFaq />);
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "xyz-khong-ton-tai-123" },
    });
    expect(screen.getByText(/Không tìm thấy/i)).toBeInTheDocument();
  });
});
