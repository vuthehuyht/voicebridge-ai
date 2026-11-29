import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import HelpPage from "./page";

describe("HelpPage", () => {
  it("renders the page heading and a contact mailto link using the configured support email", () => {
    render(<HelpPage />);
    expect(
      screen.getByRole("heading", { name: "Trung tâm trợ giúp" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "support@voicebridge.ai" })
    ).toHaveAttribute("href", "mailto:support@voicebridge.ai");
  });
});
