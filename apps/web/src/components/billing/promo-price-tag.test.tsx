import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import { PromoPriceTag } from "./promo-price-tag";

describe("PromoPriceTag", () => {
  it("renders nothing without a preview row", () => {
    const { container } = render(<PromoPriceTag item={undefined} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("shows the struck-through original, final price and savings for an eligible item", () => {
    render(
      <PromoPriceTag
        item={{
          itemCode: "PACK_L",
          originalAmountUsd: "50.00",
          discountAmountUsd: "10.00",
          finalAmountUsd: "40.00",
          eligible: true,
          reasonCode: null,
        }}
      />
    );

    expect(screen.getByLabelText("Giá gốc")).toHaveTextContent("$50.00");
    expect(screen.getByText("$40.00")).toBeInTheDocument();
    expect(screen.getByText("Tiết kiệm $10.00")).toBeInTheDocument();
  });

  it.each([
    ["PROMO_CODE_MIN_AMOUNT_NOT_MET", /chưa đạt mức tối thiểu/],
    ["PROMO_CODE_BELOW_STRIPE_MINIMUM", /tối thiểu \$0\.50 của Stripe/],
    [null, /Không thể áp dụng mã giảm giá này/],
  ])("explains why reason %s keeps the full price", (reasonCode, expected) => {
    render(
      <PromoPriceTag
        item={{
          itemCode: "PACK_S",
          originalAmountUsd: "10.00",
          discountAmountUsd: "0.00",
          finalAmountUsd: "10.00",
          eligible: false,
          reasonCode,
        }}
      />
    );

    expect(screen.getByText(/Mã không áp dụng cho gói này/)).toHaveTextContent(expected);
    expect(screen.queryByText("$10.00")).not.toBeInTheDocument();
  });
});
