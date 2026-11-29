import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { ProductPageShell } from "./product-page-shell";

describe("ProductPageShell", () => {
  it("renders the badge, title, subtitle, children, and nav/CTA links", () => {
    render(
      <ProductPageShell
        badge="Phiên dịch trực tiếp"
        title="Hội thoại 1-on-1 & hội thảo quốc tế"
        subtitle="Dịch song song 10 ngôn ngữ với độ trễ dưới 500ms."
      >
        <div data-testid="product-body">Body content</div>
      </ProductPageShell>
    );

    expect(screen.getByText("Phiên dịch trực tiếp")).toBeInTheDocument();
    expect(
      screen.getByRole("heading", {
        name: "Hội thoại 1-on-1 & hội thảo quốc tế",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByText("Dịch song song 10 ngôn ngữ với độ trễ dưới 500ms.")
    ).toBeInTheDocument();
    expect(screen.getByTestId("product-body")).toBeInTheDocument();

    expect(screen.getByRole("link", { name: /Dashboard/i })).toHaveAttribute(
      "href",
      "/dashboard"
    );
    expect(
      screen.getByRole("link", { name: /Dùng thử miễn phí/i })
    ).toHaveAttribute("href", "/register");
    expect(screen.getByRole("link", { name: "VoiceBridge AI" })).toHaveAttribute(
      "href",
      "/"
    );
  });
});
