"use client";

import React, { useState } from "react";
import { useRouter } from "next/navigation";
import { AudioTechHero } from "@/components/auth/audio-tech-hero";
import { RegisterForm, type RegisterFormData } from "@/components/auth/register-form";
import { ApiError } from "@/lib/api-client";
import { AUTH_ERROR_CODE, registerHost } from "@/lib/auth-api";

export default function RegisterPage() {
  const router = useRouter();
  const [serverError, setServerError] = useState<string | null>(null);

  const handleRegisterSuccess = async (data: RegisterFormData) => {
    setServerError(null);
    try {
      const response = await registerHost({
        fullName: data.fullName,
        email: data.email,
        password: data.password,
        role: "HOST",
      });
      const searchParams = new URLSearchParams({ email: response.email });
      router.push(`/verify-otp?${searchParams.toString()}`);
    } catch (error) {
      if (error instanceof ApiError) {
        if (error.status === 409) {
          setServerError("Email này đã được đăng ký. Vui lòng đăng nhập hoặc dùng email khác.");
          return;
        }
        if (error.code === AUTH_ERROR_CODE.DISPOSABLE_EMAIL_BLOCKED) {
          setServerError(
            "Không hỗ trợ đăng ký bằng email dùng một lần. Vui lòng sử dụng email cá nhân hoặc email doanh nghiệp."
          );
          return;
        }
        if (error.status === 429 || error.code === AUTH_ERROR_CODE.RATE_LIMIT_EXCEEDED) {
          const retryAfter =
            typeof error.details === "object" &&
            error.details !== null &&
            !Array.isArray(error.details) &&
            typeof error.details.retryAfter === "number" &&
            Number.isFinite(error.details.retryAfter) &&
            error.details.retryAfter > 0
              ? error.details.retryAfter
              : null;
          const retryMinutes = retryAfter ? Math.max(1, Math.ceil(retryAfter / 60)) : null;
          setServerError(
            retryMinutes
              ? `Bạn đã gửi quá nhiều yêu cầu đăng ký từ địa chỉ mạng này. Vui lòng thử lại sau khoảng ${retryMinutes} phút.`
              : "Bạn đã gửi quá nhiều yêu cầu đăng ký từ địa chỉ mạng này. Vui lòng thử lại sau."
          );
          return;
        }
        if (error.code === AUTH_ERROR_CODE.ACCOUNT_RE_REGISTRATION_COOLDOWN) {
          const allowedAt =
            typeof error.details === "object" &&
            error.details !== null &&
            !Array.isArray(error.details) &&
            typeof error.details.reRegisterAllowedAt === "string"
              ? new Date(error.details.reRegisterAllowedAt)
              : null;
          const formattedDateTime =
            allowedAt && !Number.isNaN(allowedAt.getTime())
              ? allowedAt.toLocaleString("vi-VN", {
                  dateStyle: "short",
                  timeStyle: "short",
                })
              : null;
          setServerError(
            formattedDateTime
              ? `Email này vừa được xóa tài khoản và cần chờ đủ 7 ngày mới có thể đăng ký lại (sau ${formattedDateTime}).`
              : "Email này vừa được xóa tài khoản và cần chờ đủ 7 ngày mới có thể đăng ký lại."
          );
          return;
        }
        setServerError(error.message);
        return;
      }
      setServerError("Không thể kết nối tới máy chủ. Vui lòng thử lại sau.");
    }
  };

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 min-h-[580px]">
      {/* Left Column: Audio Technology Brand Hero */}
      <AudioTechHero
        variant="register"
        showTrialCard={true}
        className="w-full"
      />

      {/* Right Column: Interactive Registration Form */}
      <div className="flex items-center justify-center p-6 sm:p-10 bg-card">
        <RegisterForm
          onSubmitSuccess={handleRegisterSuccess}
          serverError={serverError}
        />
      </div>
    </div>
  );
}
