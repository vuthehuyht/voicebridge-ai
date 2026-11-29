import React from "react";
import { describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen } from "@testing-library/react";
import { SocialSsoButtons } from "./social-sso-buttons";

describe("SocialSsoButtons", () => {
  it("renders Google and Apple buttons labeled for register mode by default", () => {
    render(<SocialSsoButtons />);

    expect(
      screen.getByRole("button", { name: "Đăng ký với Google" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Đăng ký với Apple" })
    ).toBeInTheDocument();
  });

  it("labels both buttons for login mode", () => {
    render(<SocialSsoButtons mode="login" />);

    expect(
      screen.getByRole("button", { name: "Đăng nhập với Google" })
    ).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Đăng nhập với Apple" })
    ).toBeInTheDocument();
  });

  it("invokes onGoogleClick when the Google button is clicked", () => {
    const onGoogleClick = vi.fn();
    render(<SocialSsoButtons onGoogleClick={onGoogleClick} />);

    fireEvent.click(screen.getByRole("button", { name: /Google/i }));

    expect(onGoogleClick).toHaveBeenCalledTimes(1);
  });

  it("invokes onAppleClick when the Apple button is clicked", () => {
    const onAppleClick = vi.fn();
    render(<SocialSsoButtons onAppleClick={onAppleClick} />);

    fireEvent.click(screen.getByRole("button", { name: /Apple/i }));

    expect(onAppleClick).toHaveBeenCalledTimes(1);
  });
});
