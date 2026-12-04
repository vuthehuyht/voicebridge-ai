import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { BillingInfoForm } from "./billing-info-form";
import { saveAuthSession } from "@/lib/auth-storage";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";
import type { UserMe } from "@/lib/user-api";

const sampleUserMe: UserMe = {
  id: "user-1",
  email: "host@example.com",
  role: "HOST",
  status: "ACTIVE",
  fullName: "Nguyen Van A",
  phoneNumber: null,
  bio: null,
  avatarUrl: null,
  timezone: "Asia/Ho_Chi_Minh",
  defaultSourceLang: "vi-VN",
  defaultTargetLangs: ["en-US"],
  companyName: "VoiceBridge JSC",
  taxCode: "0101234567",
  companyAddress: "District 1, HCMC",
  preferences: { vadSensitivity: "medium", subtitleMode: "bilingual" },
  wallet: null,
};

describe("BillingInfoForm", () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.sessionStorage.clear();
    saveAuthSession(
      {
        tokens: {
          accessToken: "valid-token",
          idToken: "id-token",
          expiresIn: 3600,
          tokenType: "Bearer",
        },
        user: {
          id: "user-1",
          email: "host@example.com",
          role: "HOST",
          status: "ACTIVE",
          fullName: "Nguyen Van A",
          defaultSourceLang: "vi-VN",
          defaultTargetLangs: ["en-US"],
          timezone: "Asia/Ho_Chi_Minh",
        },
      },
      true
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
    resetLocaleStoreForTests();
  });

  it("renders with initial billing values from the user prop", () => {
    render(<BillingInfoForm user={sampleUserMe} onUpdated={vi.fn()} />);

    expect(screen.getByLabelText("Tên công ty / Tổ chức")).toHaveValue(
      "VoiceBridge JSC"
    );
    expect(screen.getByLabelText("Mã số thuế")).toHaveValue("0101234567");
    expect(screen.getByLabelText("Địa chỉ xuất hóa đơn")).toHaveValue(
      "District 1, HCMC"
    );
  });

  it("shows a client-side validation error for an invalid tax code", () => {
    render(<BillingInfoForm user={sampleUserMe} onUpdated={vi.fn()} />);

    fireEvent.change(screen.getByLabelText("Mã số thuế"), {
      target: { value: "123" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Lưu thông tin VAT/i }));

    expect(screen.getByRole("alert")).toHaveTextContent(
      /Mã số thuế phải gồm 10 hoặc 13 chữ số/i
    );
  });

  it("submits PUT /api/v1/users/me/billing-info and calls onUpdated on success", async () => {
    const onUpdated = vi.fn();
    const updatedUser: UserMe = { ...sampleUserMe, companyName: "New Co" };
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(JSON.stringify(updatedUser), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      })
    );

    render(<BillingInfoForm user={sampleUserMe} onUpdated={onUpdated} />);

    fireEvent.change(screen.getByLabelText("Tên công ty / Tổ chức"), {
      target: { value: "New Co" },
    });
    fireEvent.click(screen.getByRole("button", { name: /Lưu thông tin VAT/i }));

    await waitFor(() => {
      expect(
        screen.getByText("Đã lưu thông tin xuất hóa đơn VAT.")
      ).toBeInTheDocument();
    });
    expect(onUpdated).toHaveBeenCalledWith(updatedUser);
    expect(fetchSpy).toHaveBeenCalledWith(
      "http://localhost:8000/api/v1/users/me/billing-info",
      expect.objectContaining({ method: "PUT" })
    );
  });

  it("surfaces a server error message when the API call fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "VALIDATION_ERROR", message: "Dữ liệu không hợp lệ." },
        }),
        { status: 422, headers: { "Content-Type": "application/json" } }
      )
    );

    render(<BillingInfoForm user={sampleUserMe} onUpdated={vi.fn()} />);

    fireEvent.click(screen.getByRole("button", { name: /Lưu thông tin VAT/i }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Dữ liệu nhập vào chưa hợp lệ. Vui lòng kiểm tra lại."
    );
  });

  it("renders English labels and save button when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <BillingInfoForm user={sampleUserMe} onUpdated={vi.fn()} />
      </I18nProvider>
    );

    expect(screen.getByText("Company & VAT billing details")).toBeInTheDocument();
    expect(screen.getByLabelText("Tax ID")).toHaveValue("0101234567");
    expect(screen.getByRole("button", { name: "Save VAT details" })).toBeInTheDocument();
  });
});
