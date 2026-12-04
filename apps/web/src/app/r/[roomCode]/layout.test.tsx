import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";
import GuestRoomLayout, { generateStaticParams } from "./layout";

describe("GuestRoomLayout", () => {
  it("pre-renders only the static export placeholder", () => {
    expect(generateStaticParams()).toEqual([{ roomCode: STATIC_EXPORT_PARAM_PLACEHOLDER }]);
  });

  it("renders its children unchanged", () => {
    render(
      <GuestRoomLayout>
        <p>child content</p>
      </GuestRoomLayout>,
    );
    expect(screen.getByText("child content")).toBeInTheDocument();
  });
});
