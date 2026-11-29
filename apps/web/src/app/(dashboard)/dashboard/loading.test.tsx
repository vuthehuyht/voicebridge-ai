import React from "react";
import { describe, expect, it } from "vitest";
import { render } from "@testing-library/react";
import DashboardLoading from "./loading";

describe("DashboardLoading", () => {
  it("renders the dashboard skeleton placeholder without crashing", () => {
    const { container } = render(<DashboardLoading />);
    expect(container.firstChild).not.toBeNull();
  });
});
