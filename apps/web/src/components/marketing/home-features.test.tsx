import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { HomeFeatures } from "./home-features";

describe("HomeFeatures", () => {
  it("renders five benefit-led feature cards under #feat", () => {
    const { container } = render(<HomeFeatures />);
    expect(container.querySelector("section#feat")).not.toBeNull();
    const titles = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(titles).toEqual([
      "Phụ đề trực tiếp",
      "Giọng đọc bản dịch",
      "Quét QR là vào",
      "Họp hai chiều",
      "Biên bản và tóm tắt AI",
    ]);
  });

  it("shows the sample AI summary and the export formats", () => {
    render(<HomeFeatures />);
    expect(screen.getByText(/gửi bảng giá đại lý/)).toBeInTheDocument();
    for (const format of ["TXT", "SRT", "VTT", "CSV", "MD"]) {
      expect(screen.getByText(format)).toBeInTheDocument();
    }
    // Free has no downloads and Pro only TXT/MD, so the chips carry a plan caveat.
    expect(screen.getByText("Định dạng tải về tùy theo gói.")).toBeInTheDocument();
  });

  it("marks two-way meetings as coming soon", () => {
    render(<HomeFeatures />);
    const card = screen.getByRole("heading", { level: 3, name: "Họp hai chiều" }).closest("div");
    expect(card).toHaveTextContent("Sắp ra mắt");
    expect(screen.getAllByText("Sắp ra mắt")).toHaveLength(1);
  });
});
