"use client";

import React from "react";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useI18n } from "@/lib/i18n/provider";
import { translateFromDictionary } from "@/lib/i18n/translate";
import { DEFAULT_LOCALE, type Locale } from "@/lib/i18n/types";
import { cn } from "@/lib/utils";

export interface PasswordStrengthResult {
  score: number; // 0 to 4
  label: string;
  colorClass: string;
}

/**
 * Calculates password strength score (0-4) based on length, complexity and character variety.
 */
export function calculatePasswordStrength(
  password: string,
  locale: Locale = DEFAULT_LOCALE
): PasswordStrengthResult {
  if (!password) {
    return {
      score: 0,
      label: translateFromDictionary(authMessages, locale, "passwordMeter.empty"),
      colorClass: "bg-muted",
    };
  }

  let points = 0;

  // Length & complexity checks aligned with backend & Cognito password policy
  const hasLower = /[a-z]/.test(password);
  const hasUpper = /[A-Z]/.test(password);
  const hasLetters = hasLower || hasUpper;
  const hasNumbers = /[0-9]/.test(password);
  const hasSpecial = /[!@#$%^&*(),.?":{}|<>\-_+=~`[\]\\;/']/.test(password);
  const isAsciiWithoutEdgeSpaces =
    password === password.trim() && /^[\x20-\x7E]+$/.test(password);

  if (password.length >= 6) points += 1;
  if (password.length >= 8) points += 1;
  if (hasLetters && hasNumbers) points += 1;
  if (
    password.length >= 8 &&
    hasLower &&
    hasUpper &&
    hasNumbers &&
    hasSpecial &&
    isAsciiWithoutEdgeSpaces
  ) {
    points += 1;
  }

  // Clamp points to 1..4 when password is not empty
  const score = Math.min(Math.max(points, 1), 4);

  switch (score) {
    case 1:
      return {
        score: 1,
        label: translateFromDictionary(authMessages, locale, "passwordMeter.weak"),
        colorClass: "bg-red-500",
      };
    case 2:
      return {
        score: 2,
        label: translateFromDictionary(authMessages, locale, "passwordMeter.fair"),
        colorClass: "bg-amber-500",
      };
    case 3:
      return {
        score: 3,
        label: translateFromDictionary(authMessages, locale, "passwordMeter.good"),
        colorClass: "bg-blue-500",
      };
    case 4:
    default:
      return {
        score: 4,
        label: translateFromDictionary(authMessages, locale, "passwordMeter.strong"),
        colorClass: "bg-emerald-500",
      };
  }
}

interface PasswordMeterProps {
  password: string;
  className?: string;
}

export function PasswordMeter({ password, className }: PasswordMeterProps) {
  const { locale } = useI18n();
  const { score, label, colorClass } = calculatePasswordStrength(password, locale);

  return (
    <div className={cn("space-y-1.5", className)}>
      <div className="flex gap-1.5" aria-hidden="true">
        {[1, 2, 3, 4].map((step) => {
          const isActive = score >= step;
          return (
            <div
              key={step}
              data-testid="password-strength-bar"
              className={cn(
                "h-1.5 flex-1 rounded-full transition-colors duration-200",
                isActive ? colorClass : "bg-muted"
              )}
            />
          );
        })}
      </div>
      <p
        className={cn(
          "text-xs font-medium transition-colors duration-200",
          score === 0 && "text-muted-foreground",
          score === 1 && "text-red-500",
          score === 2 && "text-amber-500",
          score === 3 && "text-blue-500",
          score === 4 && "text-emerald-500"
        )}
      >
        {label}
      </p>
    </div>
  );
}
