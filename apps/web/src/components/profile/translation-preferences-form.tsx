"use client";

import React, { useState } from "react";
import { CheckCircle2, Globe2, Loader2, Save } from "lucide-react";
import { apiErrorMessage } from "@/lib/api-base";
import { profileMessages } from "@/lib/i18n/messages/profile";
import { useDomainTranslator } from "@/lib/i18n/provider";
import {
  SUPPORTED_LANGUAGE_OPTIONS,
  type UserMe,
  type UserPreferencesSettings,
  updatePreferences,
} from "@/lib/user-api";
import { cn } from "@/lib/utils";

interface TranslationPreferencesFormProps {
  user: UserMe;
  onUpdated: (nextUser: UserMe) => void;
}

export function TranslationPreferencesForm({
  user,
  onUpdated,
}: TranslationPreferencesFormProps) {
  const t = useDomainTranslator(profileMessages);
  const [defaultSourceLang, setDefaultSourceLang] = useState(
    user.defaultSourceLang
  );
  const [defaultTargetLangs, setDefaultTargetLangs] = useState<string[]>(
    user.defaultTargetLangs.length > 0 ? user.defaultTargetLangs : ["en-US"]
  );
  const [vadSensitivity, setVadSensitivity] = useState<
    NonNullable<UserPreferencesSettings["vadSensitivity"]>
  >(user.preferences?.vadSensitivity ?? "medium");
  const [subtitleMode, setSubtitleMode] = useState<
    NonNullable<UserPreferencesSettings["subtitleMode"]>
  >(user.preferences?.subtitleMode ?? "bilingual");
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [success, setSuccess] = useState<string | null>(null);

  const toggleTargetLang = (code: string) => {
    setError(null);
    setDefaultTargetLangs((prev) => {
      if (prev.includes(code)) {
        return prev.filter((item) => item !== code);
      }
      if (prev.length >= 10) {
        setError(t("prefs.errMaxTargets"));
        return prev;
      }
      return [...prev, code];
    });
  };

  const handleSubmit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(null);
    setSuccess(null);

    if (defaultTargetLangs.length === 0) {
      setError(t("prefs.errMinTargets"));
      return;
    }

    setIsSaving(true);
    try {
      const updated = await updatePreferences({
        defaultSourceLang,
        defaultTargetLangs,
        preferences: {
          vadSensitivity,
          subtitleMode,
        },
      });
      onUpdated(updated);
      setSuccess(t("prefs.saveSuccess"));
    } catch (err) {
      setError(apiErrorMessage(err, t("prefs.saveError")));
    } finally {
      setIsSaving(false);
    }
  };

  return (
    <section className="rounded-2xl border border-border bg-card p-6 shadow-sm">
      <div className="flex items-center gap-2.5 border-b border-border/80 pb-4">
        <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600/10 text-indigo-600">
          <Globe2 className="h-4 w-4" />
        </div>
        <div>
          <h2 className="text-base font-semibold text-foreground">
            {t("prefs.title")}
          </h2>
          <p className="text-xs text-muted-foreground">{t("prefs.subtitle")}</p>
        </div>
      </div>

      <form onSubmit={(e) => void handleSubmit(e)} className="mt-5 space-y-5">
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <div className="space-y-1.5">
            <label
              htmlFor="pref-source-lang"
              className="block text-xs font-semibold text-foreground"
            >
              {t("prefs.sourceLangLabel")}
            </label>
            <select
              id="pref-source-lang"
              value={defaultSourceLang}
              onChange={(e) => setDefaultSourceLang(e.target.value)}
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
            >
              {SUPPORTED_LANGUAGE_OPTIONS.map((lang) => (
                <option key={lang.code} value={lang.code}>
                  {lang.code === "vi-VN" ? t("prefs.langViLabel") : lang.label}
                </option>
              ))}
            </select>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="pref-vad"
              className="block text-xs font-semibold text-foreground"
            >
              {t("prefs.vadLabel")}
            </label>
            <select
              id="pref-vad"
              value={vadSensitivity}
              onChange={(e) =>
                setVadSensitivity(
                  e.target.value as NonNullable<
                    UserPreferencesSettings["vadSensitivity"]
                  >
                )
              }
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
            >
              <option value="low">{t("prefs.vadLow")}</option>
              <option value="medium">{t("prefs.vadMedium")}</option>
              <option value="high">{t("prefs.vadHigh")}</option>
            </select>
          </div>

          <div className="space-y-1.5">
            <label
              htmlFor="pref-subtitle-mode"
              className="block text-xs font-semibold text-foreground"
            >
              {t("prefs.subtitleModeLabel")}
            </label>
            <select
              id="pref-subtitle-mode"
              value={subtitleMode}
              onChange={(e) =>
                setSubtitleMode(
                  e.target.value as NonNullable<
                    UserPreferencesSettings["subtitleMode"]
                  >
                )
              }
              className="w-full rounded-xl border border-border bg-background px-3.5 py-2.5 text-sm text-foreground outline-none transition-colors focus:border-indigo-600 focus:ring-2 focus:ring-indigo-600/15"
            >
              <option value="bilingual">{t("prefs.modeBilingual")}</option>
              <option value="target_only">{t("prefs.modeTargetOnly")}</option>
            </select>
          </div>
        </div>

        <div className="space-y-2">
          <div className="flex items-center justify-between">
            <span className="text-xs font-semibold text-foreground">
              {t("prefs.targetLangsLabel")}
            </span>
            <span className="text-xs text-muted-foreground">
              {t("prefs.selectedCount", { count: defaultTargetLangs.length })}
            </span>
          </div>
          <div className="flex flex-wrap gap-2">
            {SUPPORTED_LANGUAGE_OPTIONS.map((lang) => {
              const selected = defaultTargetLangs.includes(lang.code);
              return (
                <button
                  key={lang.code}
                  type="button"
                  aria-pressed={selected}
                  onClick={() => toggleTargetLang(lang.code)}
                  className={cn(
                    "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors",
                    selected
                      ? "border-indigo-600 bg-indigo-600 text-white"
                      : "border-border bg-background text-foreground hover:bg-muted"
                  )}
                >
                  {lang.code === "vi-VN" ? t("prefs.langViLabel") : lang.label}
                </button>
              );
            })}
          </div>
        </div>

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
            disabled={isSaving}
            className="inline-flex items-center gap-2 rounded-xl bg-indigo-600 px-4 py-2.5 text-xs font-semibold text-white shadow-sm transition-colors hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {isSaving ? (
              <>
                <Loader2 className="h-4 w-4 animate-spin" />
                <span>{t("prefs.savingBtn")}</span>
              </>
            ) : (
              <>
                <Save className="h-4 w-4" />
                <span>{t("prefs.saveBtn")}</span>
              </>
            )}
          </button>
        </div>
      </form>
    </section>
  );
}
