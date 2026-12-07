import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { act, fireEvent, render, screen } from "@testing-library/react";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import { homeMessages } from "@/lib/i18n/messages/home";
import { DEMO_INTERVAL_MS, DEMO_LISTENER_TOTAL, HeroDemo } from "./hero-demo";

const vi1 = homeMessages.vi["demo.line.vi.1"];
const vi2 = homeMessages.vi["demo.line.vi.2"];
const en1 = homeMessages.vi["demo.line.en.1"];
const ja2 = homeMessages.vi["demo.line.ja.2"];

function stubReducedMotion(matches: boolean) {
  vi.spyOn(window, "matchMedia").mockImplementation(
    (query: string) =>
      ({
        matches: query.includes("prefers-reduced-motion") ? matches : false,
        media: query,
        onchange: null,
        addListener: () => {},
        removeListener: () => {},
        addEventListener: () => {},
        removeEventListener: () => {},
        dispatchEvent: () => false,
      }) as MediaQueryList
  );
}

describe("HeroDemo", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("starts on the first scripted line with the English source in the speaker card", () => {
    render(<HeroDemo />);
    expect(screen.getByText(vi1)).toHaveAttribute("aria-current", "true");
    expect(screen.getByText(`"${en1}"`)).toBeInTheDocument();
  });

  it("advances to the next line every interval", () => {
    render(<HeroDemo />);
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS);
    });
    expect(screen.getByText(vi2)).toHaveAttribute("aria-current", "true");
  });

  it("switches the subtitle language at the same position when a chip is clicked", () => {
    render(<HeroDemo />);
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS);
    });
    const ja = screen.getByRole("button", { name: "日本語" });
    fireEvent.click(ja);
    expect(ja).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("button", { name: "Tiếng Việt" })).toHaveAttribute(
      "aria-pressed",
      "false"
    );
    expect(screen.getByText(ja2)).toHaveAttribute("aria-current", "true");
  });

  it("keeps its position when the UI locale changes mid-demo", () => {
    render(
      <I18nProvider>
        <HeroDemo />
      </I18nProvider>
    );
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS);
    });
    act(() => {
      setCurrentLocale("en");
    });
    expect(screen.getByText(homeMessages.en["demo.caption"])).toBeInTheDocument();
    expect(screen.getByText(vi2)).toHaveAttribute("aria-current", "true");
  });

  it("does not auto-advance when the user prefers reduced motion", () => {
    stubReducedMotion(true);
    render(<HeroDemo />);
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS * 2);
    });
    expect(screen.getByText(vi1)).toHaveAttribute("aria-current", "true");
    expect(screen.queryByText(vi2)).toBeNull();
  });

  it("pauses and resumes the loop from its control (WCAG 2.2.2)", () => {
    render(<HeroDemo />);
    fireEvent.click(screen.getByRole("button", { name: "Tạm dừng bản mô phỏng" }));
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS * 2);
    });
    expect(screen.getByText(vi1)).toHaveAttribute("aria-current", "true");
    fireEvent.click(screen.getByRole("button", { name: "Tiếp tục bản mô phỏng" }));
    act(() => {
      vi.advanceTimersByTime(DEMO_INTERVAL_MS);
    });
    expect(screen.getByText(vi2)).toHaveAttribute("aria-current", "true");
  });

  it("offers resume instead of pause when the user prefers reduced motion", () => {
    stubReducedMotion(true);
    render(<HeroDemo />);
    expect(screen.getByRole("button", { name: "Tiếp tục bản mô phỏng" })).toBeInTheDocument();
  });

  it("shows one room-wide listener total, never a per-language split", () => {
    const { container } = render(<HeroDemo />);
    expect(screen.getByText(`${DEMO_LISTENER_TOTAL} người`)).toBeInTheDocument();
    const overlays = Array.from(container.querySelectorAll('[data-demo-overlay="true"]'));
    expect(overlays.at(-1)).not.toHaveTextContent(/日本語|한국어|Tiếng Việt/);
  });

  it("clears its timer on unmount", () => {
    const { unmount } = render(<HeroDemo />);
    unmount();
    expect(vi.getTimerCount()).toBe(0);
  });

  it("lets clicks pass through the decorative overlay cards so the chips stay usable", () => {
    const { container } = render(<HeroDemo />);
    const overlays = container.querySelectorAll('[data-demo-overlay="true"]');
    expect(overlays).toHaveLength(2);
    for (const overlay of overlays) {
      expect(overlay).toHaveAttribute("aria-hidden", "true");
      expect(overlay.className).toContain("pointer-events-none");
      // Floating placement only where the column is wide enough not to cover the phone.
      expect(overlay.className).not.toMatch(/(^|\s)lg:absolute/);
    }
  });
});

