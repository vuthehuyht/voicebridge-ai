"use client";

import React, { useRef, useEffect } from "react";
import { authMessages } from "@/lib/i18n/messages/auth";
import { useDomainTranslator } from "@/lib/i18n/provider";
import { cn } from "@/lib/utils";

interface OtpInput6Props {
  value: string;
  onChange: (value: string) => void;
  onComplete?: (value: string) => void;
  disabled?: boolean;
  hasError?: boolean;
  className?: string;
}

export function OtpInput6({
  value,
  onChange,
  onComplete,
  disabled = false,
  hasError = false,
  className,
}: OtpInput6Props) {
  const t = useDomainTranslator(authMessages);
  const inputRefs = useRef<(HTMLInputElement | null)[]>([]);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;

  // Array of 6 characters
  const digits = Array.from({ length: 6 }, (_, i) => value[i] || "");

  useEffect(() => {
    // Only trigger onComplete when value reaches 6 digits (ref avoids re-firing on callback identity changes)
    if (value.length === 6 && onCompleteRef.current) {
      onCompleteRef.current(value);
    }
  }, [value]);

  const handleChange = (index: number, e: React.ChangeEvent<HTMLInputElement>) => {
    const val = e.target.value.replace(/[^0-9]/g, "");
    if (!val) {
      // Cleared
      const newDigits = [...digits];
      newDigits[index] = "";
      onChange(newDigits.join(""));
      return;
    }

    // Take the last character typed
    const char = val[val.length - 1];
    const newDigits = [...digits];
    newDigits[index] = char;
    const nextValue = newDigits.join("");
    onChange(nextValue);

    // Auto focus next input
    if (index < 5 && char) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handleKeyDown = (index: number, e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Backspace") {
      if (!digits[index] && index > 0) {
        // Move back and clear previous
        const newDigits = [...digits];
        newDigits[index - 1] = "";
        onChange(newDigits.join(""));
        inputRefs.current[index - 1]?.focus();
      }
    } else if (e.key === "ArrowLeft" && index > 0) {
      inputRefs.current[index - 1]?.focus();
    } else if (e.key === "ArrowRight" && index < 5) {
      inputRefs.current[index + 1]?.focus();
    }
  };

  const handlePaste = (e: React.ClipboardEvent<HTMLInputElement>) => {
    e.preventDefault();
    const pastedData = e.clipboardData
      .getData("text/plain")
      .replace(/[^0-9]/g, "")
      .slice(0, 6);

    if (pastedData) {
      onChange(pastedData);
      const focusIndex = Math.min(pastedData.length, 5);
      inputRefs.current[focusIndex]?.focus();
    }
  };

  return (
    <div className={cn("flex items-center justify-between gap-2 sm:gap-2.5", className)}>
      {digits.map((digit, i) => (
        <input
          key={i}
          ref={(el) => {
            inputRefs.current[i] = el;
          }}
          type="text"
          inputMode="numeric"
          pattern="[0-9]*"
          maxLength={1}
          autoComplete="one-time-code"
          value={digit}
          disabled={disabled}
          onChange={(e) => handleChange(i, e)}
          onKeyDown={(e) => handleKeyDown(i, e)}
          onPaste={handlePaste}
          aria-label={t("otp.digitAria", { index: i + 1 })}
          className={cn(
            "h-12 w-11 sm:h-14 sm:w-12 rounded-lg border text-center text-xl font-bold transition-all shadow-sm",
            "bg-background text-foreground focus-visible:outline-none focus-visible:ring-2",
            digit
              ? "border-primary/80 ring-1 ring-primary/30"
              : "border-border",
            hasError
              ? "border-destructive focus-visible:ring-destructive/30"
              : "focus-visible:border-primary focus-visible:ring-primary/20",
            disabled && "cursor-not-allowed opacity-50"
          )}
        />
      ))}
    </div>
  );
}
