import React from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import CustomVocabulariesProductPage from "./page";

describe("CustomVocabulariesProductPage (/products/custom-vocabularies)", () => {
  it("renders the page title and the Cloud domain example by default", () => {
    render(<CustomVocabulariesProductPage />);

    expect(
      screen.getByRole("heading", {
        name: "Chuẩn hóa tên thương hiệu & thuật ngữ chuyên ngành",
      })
    ).toBeInTheDocument();
    expect(screen.getByText("ElastiCache")).toBeInTheDocument();
    expect(
      screen.getByText(/Hệ thống dùng ElastiCache và AppSync Events/)
    ).toBeInTheDocument();
  });

  it("switches to the Medical domain example when its tab is clicked", () => {
    render(<CustomVocabulariesProductPage />);

    fireEvent.click(
      screen.getByRole("button", { name: /Y khoa & dược phẩm/i })
    );

    expect(screen.getByText("Metformin")).toBeInTheDocument();
    expect(
      screen.getByText(/làm siêu âm tim Echocardiography/)
    ).toBeInTheDocument();
    expect(screen.queryByText("ElastiCache")).not.toBeInTheDocument();
  });
});
