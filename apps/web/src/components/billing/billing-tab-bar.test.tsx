import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { BillingTabBar } from "./billing-tab-bar";

describe("BillingTabBar", () => {
  it("renders the 4 billing tabs and marks only the active one as selected", () => {
    render(<BillingTabBar activeTab="packs" onChange={vi.fn()} />);

    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.textContent)).toEqual([
      "Gói dịch vụ",
      "Mua thêm Credit",
      "Lịch sử nạp tiền",
      "Lịch sử sử dụng",
    ]);
    expect(screen.getByRole("tab", { name: "Mua thêm Credit" })).toHaveAttribute(
      "aria-selected",
      "true"
    );
    expect(screen.getByRole("tab", { name: "Gói dịch vụ" })).toHaveAttribute(
      "aria-selected",
      "false"
    );
  });

  it("reports the clicked tab id", () => {
    const onChange = vi.fn();
    render(<BillingTabBar activeTab="plans" onChange={onChange} />);

    fireEvent.click(screen.getByRole("tab", { name: "Lịch sử sử dụng" }));

    expect(onChange).toHaveBeenCalledWith("usage-history");
  });
});
