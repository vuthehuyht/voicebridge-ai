import React from "react";
import type { Metadata } from "next";
import Link from "next/link";
import { ArrowLeft, AudioWaveform, HelpCircle, ShieldCheck } from "lucide-react";
import { getSupportEmail } from "@/lib/support-email";
import { HelpFaq } from "./help-faq";

export const metadata: Metadata = {
  title: "Trung tâm trợ giúp | VoiceBridge AI",
  description:
    "Câu hỏi thường gặp về tài khoản, phòng dịch, Credit & thanh toán, quyền Host/Listener, biên bản & tóm tắt AI, bảo mật của VoiceBridge AI.",
};

export default function HelpPage() {
  const supportEmail = getSupportEmail();

  return (
    <div className="flex-1 bg-slate-50/70">
      <div className="border-b border-border bg-card/90">
        <div className="mx-auto flex h-16 max-w-4xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <Link href="/" className="inline-flex items-center gap-2.5">
            <span className="flex h-8 w-8 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-600 to-indigo-700 text-white shadow-sm">
              <AudioWaveform className="h-4 w-4" />
            </span>
            <span className="text-sm font-bold tracking-tight text-foreground">
              VoiceBridge AI
            </span>
          </Link>
          <div className="flex items-center gap-4 text-xs font-semibold">
            <Link
              href="/terms"
              className="text-muted-foreground transition-colors hover:text-foreground"
            >
              Điều khoản sử dụng
            </Link>
            <Link
              href="/privacy"
              className="text-muted-foreground transition-colors hover:text-foreground"
            >
              Chính sách bảo mật
            </Link>
            <Link
              href="/dashboard"
              className="inline-flex items-center gap-1.5 rounded-lg border border-border bg-background px-3 py-1.5 text-foreground transition-colors hover:bg-muted"
            >
              <ArrowLeft className="h-3.5 w-3.5" />
              <span>Quay lại</span>
            </Link>
          </div>
        </div>
      </div>

      <main className="mx-auto max-w-4xl px-4 py-10 sm:px-6 lg:px-8">
        <div className="rounded-2xl border border-border bg-card p-6 shadow-sm sm:p-10">
          <div className="flex flex-wrap items-center gap-2">
            <span className="inline-flex items-center gap-1.5 rounded-full border border-indigo-500/25 bg-indigo-500/10 px-3 py-1 text-xs font-semibold text-indigo-700">
              <HelpCircle className="h-3.5 w-3.5" />
              <span>Trung tâm trợ giúp</span>
            </span>
          </div>

          <h1 className="mt-4 text-2xl font-bold tracking-tight text-foreground sm:text-3xl">
            Trung tâm trợ giúp
          </h1>
          <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
            Tìm câu trả lời nhanh về tài khoản, phòng dịch, Credit, quyền Host/Listener,
            biên bản và bảo mật. Không tìm thấy điều bạn cần? Liên hệ đội ngũ hỗ trợ bên dưới.
          </p>

          <div className="mt-8">
            <HelpFaq />
          </div>

          <div className="mt-10 flex flex-col gap-3 rounded-xl border border-border bg-muted/40 p-4 text-xs text-muted-foreground sm:flex-row sm:items-center sm:justify-between">
            <div className="inline-flex items-center gap-2 font-medium text-foreground">
              <ShieldCheck className="h-4 w-4 text-emerald-600" />
              <span>Vẫn cần hỗ trợ thêm?</span>
            </div>
            <a
              href={`mailto:${supportEmail}`}
              className="font-semibold text-indigo-600 hover:underline"
            >
              {supportEmail}
            </a>
          </div>
        </div>
      </main>
    </div>
  );
}
