import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";
import RoomControlLayout, { generateStaticParams } from "./layout";

describe("RoomControlLayout", () => {
  it("pre-renders only the static export placeholder", () => {
    expect(generateStaticParams()).toEqual([{ roomId: STATIC_EXPORT_PARAM_PLACEHOLDER }]);
  });

  it("renders its children unchanged", () => {
    render(
      <RoomControlLayout>
        <p>child content</p>
      </RoomControlLayout>,
    );
    expect(screen.getByText("child content")).toBeInTheDocument();
  });
});
