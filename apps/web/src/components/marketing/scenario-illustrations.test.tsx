import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import {
  ConferenceIllustration,
  LAUNCH_LISTENERS,
  LaunchIllustration,
  PartnerIllustration,
} from "./scenario-illustrations";

describe("scenario illustrations", () => {
  it("hides the decorative conference hall from assistive tech", () => {
    const { container } = render(<ConferenceIllustration />);
    expect(container.firstElementChild).toHaveAttribute("aria-hidden", "true");
    expect(screen.getByText("Quét để xem phụ đề")).toBeInTheDocument();
  });

  it("renders the bilingual partner chat with translations", () => {
    render(<PartnerIllustration />);
    expect(screen.getByText("Bên em có thể giao lô đầu tiên vào cuối tháng Ba.")).toBeInTheDocument();
    expect(screen.getByText("第一便は3月末に納品できます。")).toBeInTheDocument();
  });

  it("shows the room-wide listener total against capacity and the share-link card", () => {
    const { container } = render(<LaunchIllustration />);
    expect(screen.getByText(String(LAUNCH_LISTENERS.active))).toBeInTheDocument();
    expect(container).toHaveTextContent(`/ ${LAUNCH_LISTENERS.max} · người đang nghe`);
    const widths = Array.from(container.querySelectorAll<HTMLElement>("[style]"), (el) => el.style.width);
    expect(widths).toEqual(["52%"]);
    expect(screen.getByText("Link xem lại đã sẵn sàng")).toBeInTheDocument();
  });

  it("shows the partner reading the host's speech, not a two-way exchange", () => {
    render(<PartnerIllustration />);
    expect(screen.queryByText(/Tanaka/)).toBeNull();
    expect(screen.getAllByText("Bạn · Tiếng Việt")).toHaveLength(3);
  });
});
