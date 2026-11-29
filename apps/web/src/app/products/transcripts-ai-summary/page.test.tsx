import React from "react";
import { describe, expect, it } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import TranscriptsAiSummaryProductPage from "./page";

describe("TranscriptsAiSummaryProductPage (/products/transcripts-ai-summary)", () => {
  it("renders the title and the AI summary tab (takeaways) by default", () => {
    render(<TranscriptsAiSummaryProductPage />);

    expect(
      screen.getByRole("heading", {
        name: "Biên bản đa định dạng & tóm tắt cuộc họp bằng AI",
      })
    ).toBeInTheDocument();
    expect(
      screen.getByText("Toàn vẹn tài chính với ví Credit 3 ngăn")
    ).toBeInTheDocument();
  });

  it("switches to the full transcript tab when selected", () => {
    render(<TranscriptsAiSummaryProductPage />);

    fireEvent.click(screen.getByRole("button", { name: "Toàn bộ biên bản" }));

    expect(
      screen.getByText(
        "Chúng tôi áp dụng transaction ACID trên PostgreSQL 16 cho ví Credit 3 ngăn."
      )
    ).toBeInTheDocument();
  });

  it("jumps to the transcript tab and highlights the matching segment when a takeaway timestamp is clicked", () => {
    render(<TranscriptsAiSummaryProductPage />);

    fireEvent.click(
      screen.getByRole("button", { name: /\[08:40\] Xem câu gốc/i })
    );

    expect(
      screen.getByText(
        "Azure AI Speech tại Singapore xử lý giọng đọc tiếng Việt Neural với độ trễ mạng dưới 5ms."
      )
    ).toBeInTheDocument();
  });
});
