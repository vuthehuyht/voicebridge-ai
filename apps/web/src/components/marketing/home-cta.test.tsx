import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeCta } from "./home-cta";

describe("HomeCta", () => {
  it("invites a 1-on-1 trial and points conference buyers to Pro", () => {
    render(<HomeCta />);
    expect(
      screen.getByRole("heading", { level: 2, name: "Thử ngay với buổi họp tiếp theo của bạn" })
    ).toBeInTheDocument();
    expect(screen.getByText(/Gói Pro chỉ \$19/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /Thử miễn phí cuộc họp 1-1/ })).toHaveAttribute(
      "href",
      "/register"
    );
  });
});
