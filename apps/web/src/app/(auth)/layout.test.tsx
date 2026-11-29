import React from "react";
import { describe, expect, it } from "vitest";
import { render, screen } from "@testing-library/react";
import AuthLayout from "./layout";

describe("AuthLayout", () => {
  it("renders its children inside the centered auth card wrapper", () => {
    render(
      <AuthLayout>
        <div data-testid="auth-child">Hello</div>
      </AuthLayout>
    );

    expect(screen.getByTestId("auth-child")).toBeInTheDocument();
  });
});
