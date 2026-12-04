import React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { HelpFaq } from "./help-faq";
import { FAQ_CATEGORIES, getFaqCategories } from "./help-faq-data";

describe("HelpFaq", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });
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

  it("filters categories by search query, matching answer text case-insensitively even when the question itself has no match", () => {
    render(<HelpFaq />);
    const target = FAQ_CATEGORIES.find((c) => c.id === "billing")!.items.find((item) =>
      item.answer.includes("Stripe")
    )!;
    expect(target.question.toLowerCase()).not.toContain("stripe");
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "STRIPE" },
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

  it("does not show a different item's answer as open after filtering changes which item occupies its list position", () => {
    render(<HelpFaq />);
    const billing = FAQ_CATEGORIES.find((c) => c.id === "billing")!;
    const firstItem = billing.items[0];
    const stripeItem = billing.items.find((item) => item.answer.includes("Stripe"))!;
    fireEvent.click(screen.getByRole("button", { name: firstItem.question }));
    expect(screen.getByText(firstItem.answer)).toBeInTheDocument();
    fireEvent.change(screen.getByRole("textbox"), {
      target: { value: "stripe" },
    });
    expect(screen.queryByText(stripeItem.answer)).not.toBeInTheDocument();
  });

  it("keeps the expanded FAQ item open when switching locale from vi to en", () => {
    render(
      <I18nProvider>
        <HelpFaq />
      </I18nProvider>
    );

    const firstVi = FAQ_CATEGORIES[0].items[0];
    fireEvent.click(screen.getByRole("button", { name: firstVi.question }));
    expect(screen.getByText(firstVi.answer)).toBeInTheDocument();

    act(() => {
      setCurrentLocale("en");
    });

    const firstEn = getFaqCategories("en")[0].items[0];
    expect(screen.getByText(firstEn.answer)).toBeInTheDocument();
  });
});
