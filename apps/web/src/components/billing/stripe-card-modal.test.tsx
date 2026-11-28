import React from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { StripeCardModal } from "./stripe-card-modal";

const confirmCardSetupMock = vi.fn();
const getElementMock = vi.fn(() => ({ _type: "card" }));

vi.mock("@stripe/stripe-js", () => ({
  loadStripe: vi.fn(() => Promise.resolve({ id: "mock-stripe" })),
}));

vi.mock("@stripe/react-stripe-js", () => ({
  Elements: ({ children }: { children: React.ReactNode }) => (
    <div data-testid="stripe-elements-provider">{children}</div>
  ),
  CardElement: () => <div data-testid="stripe-card-element" />,
  useStripe: () => ({ confirmCardSetup: confirmCardSetupMock }),
  useElements: () => ({ getElement: getElementMock }),
}));

describe("StripeCardModal", () => {
  afterEach(() => {
    confirmCardSetupMock.mockReset();
    getElementMock.mockClear();
  });

  it("returns null when closed or missing clientSecret", () => {
    const { container } = render(
      <StripeCardModal
        isOpen={false}
        clientSecret="seti_live_secret_1"
        publishableKey="pk_test_123"
        onClose={vi.fn()}
        onConfirmed={vi.fn()}
      />
    );
    expect(container.firstChild).toBeNull();
  });

  it("shows a configuration warning when publishableKey is missing", () => {
    render(
      <StripeCardModal
        isOpen={true}
        clientSecret="seti_live_secret_1"
        publishableKey=""
        onClose={vi.fn()}
        onConfirmed={vi.fn()}
      />
    );
    expect(screen.getByRole("alert")).toHaveTextContent("NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY");
  });

  it("confirms SetupIntent via Stripe Elements and passes paymentMethodId to onConfirmed", async () => {
    confirmCardSetupMock.mockResolvedValueOnce({
      setupIntent: { payment_method: "pm_live_visa_4242" },
    });
    const onConfirmed = vi.fn().mockResolvedValue(undefined);

    render(
      <StripeCardModal
        isOpen={true}
        clientSecret="seti_live_123_secret_abc"
        publishableKey="pk_test_123"
        onClose={vi.fn()}
        onConfirmed={onConfirmed}
      />
    );

    expect(screen.getByTestId("stripe-card-element")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Lưu thẻ mặc định" }));

    await waitFor(() => {
      expect(confirmCardSetupMock).toHaveBeenCalledWith("seti_live_123_secret_abc", {
        payment_method: { card: { _type: "card" } },
      });
      expect(onConfirmed).toHaveBeenCalledWith("pm_live_visa_4242");
    });
  });

  it("displays Stripe validation error when confirmCardSetup fails", async () => {
    confirmCardSetupMock.mockResolvedValueOnce({
      error: { message: "Your card number is incomplete." },
    });
    const onConfirmed = vi.fn();

    render(
      <StripeCardModal
        isOpen={true}
        clientSecret="seti_live_123_secret_abc"
        publishableKey="pk_test_123"
        onClose={vi.fn()}
        onConfirmed={onConfirmed}
      />
    );

    fireEvent.click(screen.getByRole("button", { name: "Lưu thẻ mặc định" }));

    await waitFor(() => {
      expect(screen.getByRole("alert")).toHaveTextContent("Your card number is incomplete.");
    });
    expect(onConfirmed).not.toHaveBeenCalled();
  });
});
