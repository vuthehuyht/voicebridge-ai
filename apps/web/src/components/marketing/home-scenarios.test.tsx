import React from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { HomeScenarios } from "./home-scenarios";

const CONFERENCE = "Hàng trăm khách mời, mỗi người một ngôn ngữ";
const PARTNER = "Bạn nói tiếng mẹ đẻ, đối tác đọc bằng tiếng của họ";

describe("HomeScenarios", () => {
  it("renders an accessible tablist with the conference scenario selected first", () => {
    render(<HomeScenarios />);
    const tabs = within(screen.getByRole("tablist")).getAllByRole("tab");
    expect(tabs).toHaveLength(3);
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(tabs[1]).toHaveAttribute("tabindex", "-1");
    expect(tabs[2]).toHaveAttribute("tabindex", "-1");
    const panel = screen.getByRole("tabpanel");
    expect(panel).toHaveAttribute("aria-labelledby", tabs[0].id);
    expect(within(panel).getByRole("heading", { name: CONFERENCE })).toBeInTheDocument();
    expect(within(panel).getAllByRole("listitem")).toHaveLength(4);
  });

  it("shows only the clicked scenario panel", () => {
    render(<HomeScenarios />);
    fireEvent.click(screen.getByRole("tab", { name: /Họp với đối tác nước ngoài/ }));
    expect(screen.getByRole("heading", { name: PARTNER })).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: CONFERENCE })).toBeNull();
    expect(screen.getAllByRole("tabpanel")).toHaveLength(1);
  });

  it("moves selection and focus with arrow keys, wrapping at both ends", () => {
    render(<HomeScenarios />);
    const tabs = screen.getAllByRole("tab");
    tabs[0].focus();
    fireEvent.keyDown(tabs[0], { key: "ArrowLeft" });
    expect(tabs[2]).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(tabs[2]);
    fireEvent.keyDown(tabs[2], { key: "ArrowRight" });
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(tabs[0]);
  });

  it("anchors at #use and mentions the secondary training use case", () => {
    const { container } = render(<HomeScenarios />);
    expect(container.querySelector("section#use")).not.toBeNull();
    expect(screen.getByText(/Cũng phù hợp cho lớp học/)).toBeInTheDocument();
  });

  it("jumps to the first and last tab with Home and End", () => {
    render(<HomeScenarios />);
    const tabs = screen.getAllByRole("tab");
    fireEvent.keyDown(tabs[0], { key: "End" });
    expect(tabs[2]).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(tabs[2]);
    fireEvent.keyDown(tabs[2], { key: "Home" });
    expect(tabs[0]).toHaveAttribute("aria-selected", "true");
    expect(document.activeElement).toBe(tabs[0]);
  });

  it("keeps every panel in the HTML for crawlers, hiding the inactive ones", () => {
    const { container } = render(<HomeScenarios />);
    const panels = container.querySelectorAll('[role="tabpanel"]');
    expect(panels).toHaveLength(3);
    const tabs = screen.getAllByRole("tab");
    panels.forEach((panel, index) => {
      expect(tabs[index]).toHaveAttribute("aria-controls", panel.id);
      expect(panel.hasAttribute("hidden")).toBe(index !== 0);
      // Tailwind's `grid` would beat the [hidden] preflight rule, so hidden panels drop it.
      expect(panel.classList.contains("grid")).toBe(index === 0);
    });
    expect(container).toHaveTextContent("Mọi khách hàng đều nghe trọn thông điệp");
  });
});

