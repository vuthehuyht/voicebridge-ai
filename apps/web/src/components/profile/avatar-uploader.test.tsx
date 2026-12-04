import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { AvatarUploader } from "./avatar-uploader";
import { saveAuthSession } from "@/lib/auth-storage";
import { resetLocaleStoreForTests, setCurrentLocale } from "@/lib/i18n/locale-store";
import { I18nProvider } from "@/lib/i18n/provider";

describe("AvatarUploader", () => {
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

  it("renders the initial avatar, email, and upload controls", () => {
    render(
      <AvatarUploader
        fullName="Nguyen Van A"
        email="host@example.com"
        avatarUrl={null}
        onAvatarUpdated={vi.fn()}
      />
    );

    expect(screen.getByText("host@example.com")).toBeInTheDocument();
    expect(screen.getByText("N")).toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: /Tải ảnh mới/i })
    ).toBeInTheDocument();
  });

  it("rejects an unsupported file type before calling the API", async () => {
    render(
      <AvatarUploader
        fullName="Nguyen Van A"
        email="host@example.com"
        avatarUrl={null}
        onAvatarUpdated={vi.fn()}
      />
    );

    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const fileInput = screen.getByTestId("avatar-file-input");
    const badFile = new File([new Uint8Array([1, 2, 3])], "doc.pdf", {
      type: "application/pdf",
    });
    fireEvent.change(fileInput, { target: { files: [badFile] } });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WebP/i
    );
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("rejects a file over the 2MB size limit before calling the API", async () => {
    render(
      <AvatarUploader
        fullName="Nguyen Van A"
        email="host@example.com"
        avatarUrl={null}
        onAvatarUpdated={vi.fn()}
      />
    );

    const fetchSpy = vi.spyOn(globalThis, "fetch");
    const fileInput = screen.getByTestId("avatar-file-input");
    const oversizedFile = new File([new Uint8Array(3 * 1024 * 1024)], "big.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [oversizedFile] } });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      /không được vượt quá 2MB/i
    );
    expect(fetchSpy).not.toHaveBeenCalled();
  });

  it("uploads via presigned POST -> multipart -> confirm and calls onAvatarUpdated", async () => {
    const onAvatarUpdated = vi.fn();
    const fetchSpy = vi
      .spyOn(globalThis, "fetch")
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            uploadUrl: "/api/v1/users/me/avatar/mock-upload/avatars/user-1/pic.png",
            s3Key: "avatars/user-1/pic.png",
            fields: {
              key: "avatars/user-1/pic.png",
              "Content-Type": "image/png",
            },
            expiresIn: 900,
            maxSizeBytes: 2097152,
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      )
      .mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockResolvedValueOnce(
        new Response(
          JSON.stringify({
            avatarUrl: "https://cdn.example.com/avatars/user-1/pic.png",
            s3Key: "avatars/user-1/pic.png",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } }
        )
      );

    render(
      <AvatarUploader
        fullName="Nguyen Van A"
        email="host@example.com"
        avatarUrl={null}
        onAvatarUpdated={onAvatarUpdated}
      />
    );

    const fileInput = screen.getByTestId("avatar-file-input");
    const file = new File([new Uint8Array([1, 2, 3, 4])], "pic.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [file] } });

    await waitFor(() => {
      expect(
        screen.getByText("Đã cập nhật ảnh đại diện thành công.")
      ).toBeInTheDocument();
    });
    expect(onAvatarUpdated).toHaveBeenCalledWith(
      "https://cdn.example.com/avatars/user-1/pic.png"
    );
    const uploadInit = fetchSpy.mock.calls[1][1];
    expect(uploadInit?.method).toBe("POST");
    expect(uploadInit?.body).toBeInstanceOf(FormData);
    const keys = Array.from((uploadInit?.body as FormData).keys());
    expect(keys[keys.length - 1]).toBe("file");
  });

  it("surfaces an API error when requesting the presigned upload URL fails", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(
      new Response(
        JSON.stringify({
          error: { code: "BAD_REQUEST", message: "File size mismatch." },
        }),
        { status: 400, headers: { "Content-Type": "application/json" } }
      )
    );

    render(
      <AvatarUploader
        fullName="Nguyen Van A"
        email="host@example.com"
        avatarUrl={null}
        onAvatarUpdated={vi.fn()}
      />
    );

    const fileInput = screen.getByTestId("avatar-file-input");
    const file = new File([new Uint8Array([1, 2, 3, 4])], "pic.png", {
      type: "image/png",
    });
    fireEvent.change(fileInput, { target: { files: [file] } });

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Yêu cầu không hợp lệ. Vui lòng kiểm tra lại thông tin."
    );
  });

  it("renders English headings and upload button when locale is en", () => {
    setCurrentLocale("en");
    render(
      <I18nProvider>
        <AvatarUploader
          fullName="Nguyen Van A"
          email="host@example.com"
          avatarUrl={null}
          onAvatarUpdated={vi.fn()}
        />
      </I18nProvider>
    );

    expect(screen.getByText("Avatar")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Choose a new avatar" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Upload new photo" })).toBeInTheDocument();
  });
});
