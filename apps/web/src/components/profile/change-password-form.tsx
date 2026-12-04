"use client";

import React, { useState } from "react";
import { CheckCircle2, Eye, EyeOff, KeyRound, Loader2 } from "lucide-react";
import { PasswordMeter } from "@/components/auth/password-meter";
import { apiErrorMessage } from "@/lib/api-base";
import { profileMessages } from "@/lib/i18n/messages/profile";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { changePassword } from "@/lib/user-api";

interface ChangePasswordFormProps {
  onPasswordChanged?: () => void;
}

export function ChangePasswordForm({
  onPasswordChanged,
}: ChangePasswordFormProps = {}) {
  const t = useDomainTranslator(profileMessages);
  const [oldPassword, setOldPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [showPasswords, setShowPasswords] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    if (!oldPassword) {
      setError(t("password.errOldRequired"));
      return;
    }
    if (newPassword !== newPassword.trim()) {
      setError(t("password.errNewSpaces"));
      return;
    }
    if (!/^[\x20-\x7E]+$/.test(newPassword)) {
      setError(t("password.errNewAscii"));
      return;
    }
    if (newPassword.length < 8) {
      setError(t("password.errNewMinLength"));
      return;
    }
    if (
      !/[A-Z]/.test(newPassword) ||
      !/[a-z]/.test(newPassword) ||
      !/[0-9]/.test(newPassword) ||
      !/[!@#$%^&*(),.?":{}|<>\-_+=~`[\]\\;/']/.test(newPassword)
    ) {
      setError(t("password.errNewComplexity"));
      return;
    }
    if (newPassword === oldPassword) {
      setError(t("password.errNewSameAsOld"));
      return;
    }
    if (newPassword !== confirmPassword) {
      setError(t("password.errConfirmMismatch"));
      return;
    }

    setIsSubmitting(true);
    try {
      await changePassword({ oldPassword, newPassword });
      setOldPassword("");
      setNewPassword("");
      setConfirmPassword("");
      setSuccess(t("password.saveSuccess"));
      onPasswordChanged?.();
    } catch (err) {
      setError(apiErrorMessage(err, t("password.saveError")));
    } finally {
      setIsSubmitting(false);
    }
  };

  const inputType = showPasswords ? "text" : "password";

  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex items-center justify-between border-b border-border/80 pb-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
            <KeyRound className="h-4 w-4" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-foreground">
              {t("password.title")}
            </h2>
            <p className="text-xs text-muted-foreground">{t("password.subtitle")}</p>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setShowPasswords((prev) => !prev)}
          className="inline-flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-muted-foreground transition-colors hover:bg-muted hover:text-foreground"
        >
          {showPasswords ? (
            <>
              <EyeOff className="h-3.5 w-3.5" />
              <span>{t("password.hideBtn")}</span>
            </>
          ) : (
            <>
              <Eye className="h-3.5 w-3.5" />
              <span>{t("password.showBtn")}</span>
            </>
          )}
        </button>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-4">
        <div className="space-y-1.5">
          <label
            htmlFor="pw-old"
            className="block text-xs font-semibold text-foreground"
          >
            {t("password.oldLabel")}
          </label>
          <input
            id="pw-old"
            type={inputType}
            autoComplete="current-password"
            required
            value={oldPassword}
            onChange={(e) => setOldPassword(e.target.value)}
            className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
          />
        </div>

        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <div className="space-y-1.5">
            <label
              htmlFor="pw-new"
              className="block text-xs font-semibold text-foreground"
            >
              {t("password.newLabel")}
            </label>
            <input
              id="pw-new"
              type={inputType}
              autoComplete="new-password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
            />
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="pw-confirm"
              className="block text-xs font-semibold text-foreground"
            >
              {t("password.confirmLabel")}
            </label>
            <input
              id="pw-confirm"
              type={inputType}
              autoComplete="new-password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
            />
          </div>
        </div>

        {newPassword && <PasswordMeter password={newPassword} />}

        {error && (
          <p
            role="alert"
            className="rounded-xl bg-destructive/10 px-3.5 py-2.5 text-xs font-medium text-destructive"
          >
            {error}
          </p>
        )}
        {success && (
          <p
            role="status"
            className="inline-flex items-center gap-1.5 rounded-xl bg-emerald-500/10 px-3.5 py-2.5 text-xs font-medium text-emerald-700"
          >
            <CheckCircle2 className="h-4 w-4 shrink-0" />
            <span>{success}</span>
          </p>
        )}

        <div className="flex justify-end">
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSubmitting ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>{t("password.savingBtn")}</span>
              </>
            ) : (
              <>
                <KeyRound className="h-4 w-4" />
                <span>{t("password.submitBtn")}</span>
              </>
            )}
          </button>
        </div>
      </form>
    </section>
  );
}
