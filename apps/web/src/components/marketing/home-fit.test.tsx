import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen, within } from "@testing-library/react";
import { HomeFit } from "./home-fit";

describe("HomeFit", () => {
  it("lists four good-fit and four not-yet-fit situations", () => {
    render(<HomeFit />);
    const lists = screen.getAllByRole("list");
    expect(lists).toHaveLength(2);
    expect(within(lists[0]).getAllByRole("listitem")).toHaveLength(4);
    expect(within(lists[1]).getAllByRole("listitem")).toHaveLength(4);
    expect(within(lists[1]).getByText("Địa điểm không có internet ổn định.")).toBeInTheDocument();
  });
});
