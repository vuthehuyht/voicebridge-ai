import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { STATIC_EXPORT_PARAM_PLACEHOLDER } from "@/lib/route-segment";
import AdminHostDetailLayout, { generateStaticParams } from "./layout";

describe("AdminHostDetailLayout", () => {
  it("exports static placeholder param and renders children", () => {
    expect(generateStaticParams()).toEqual([{ id: STATIC_EXPORT_PARAM_PLACEHOLDER }]);
    render(
      <AdminHostDetailLayout>
        <div>Host 360 Child</div>
      </AdminHostDetailLayout>
    );
    expect(screen.getByText("Host 360 Child")).toBeInTheDocument();
  });
});
