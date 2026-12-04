"use client";

import React from "react";
import { Globe } from "lucide-react";
import { commonMessages } from "@/lib/i18n/messages/common";
import { useDomainTranslator, useI18n } from "@/lib/i18n/provider";
import { SUPPORTED_LOCALES } from "@/lib/i18n/types";
import { cn } from "@/lib/utils";

interface LanguageSwitcherProps {
  className?: string;
}

export function LanguageSwitcher({ className }: LanguageSwitcherProps) {
  const { locale, setLocale } = useI18n();
  const t = useDomainTranslator(commonMessages);

  return (
    <div
      role="group"
      aria-label={t("languageSwitcher.ariaLabel")}
      className={cn(
        "inline-flex items-center gap-0.5 rounded-full border border-border bg-background/90 p-0.5 text-[11px] font-semibold shadow-xs",
        className
      )}
    >
      <Globe className="ml-1.5 mr-0.5 h-3 w-3 text-muted-foreground" aria-hidden="true" />
      {SUPPORTED_LOCALES.map((code) => {
        const isActive = locale === code;
        const label =
          code === "vi" ? t("languageSwitcher.viLabel") : t("languageSwitcher.enLabel");
        return (
          <button
            key={code}
            type="button"
            aria-label={label}
            aria-pressed={isActive}
            onClick={() => setLocale(code)}
            className={cn(
              "rounded-full px-2 py-0.5 uppercase tracking-wide transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-primary/40",
              isActive
                ? "bg-indigo-600 text-white shadow-xs"
                : "text-muted-foreground hover:text-foreground"
            )}
          >
            {code.toUpperCase()}
          </button>
        );
      })}
    </div>
  );
}
