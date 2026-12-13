import { act, renderHook } from "@testing-library/react";
import type React from "react";
import { afterEach, describe, expect, it } from "vitest";
import { resetLocaleStoreForTests, setCurrentLocale } from "./locale-store";
import { I18nProvider } from "./provider";
import { useLocalizedMessage } from "./use-localized-message";

function wrapper({ children }: { children: React.ReactNode }) {
  return <I18nProvider>{children}</I18nProvider>;
}

describe("useLocalizedMessage", () => {
  afterEach(() => {
    resetLocaleStoreForTests();
  });

  it("starts empty and resolves a stored message for the active locale", () => {
    setCurrentLocale("vi");
    const { result } = renderHook(() => useLocalizedMessage(), { wrapper });
    expect(result.current[0]).toBeNull();

    act(() => result.current[1]((locale) => `msg-${locale}`));
    expect(result.current[0]).toBe("msg-vi");
  });

  it("re-resolves the stored message after a locale switch", () => {
    setCurrentLocale("vi");
    const { result } = renderHook(() => useLocalizedMessage(), { wrapper });

    act(() => result.current[1]((locale) => `msg-${locale}`));
    act(() => setCurrentLocale("en"));

    expect(result.current[0]).toBe("msg-en");
  });

  it("clears the message and keeps a stable setter across renders", () => {
    setCurrentLocale("en");
    const { result, rerender } = renderHook(() => useLocalizedMessage(), { wrapper });
    const firstSetter = result.current[1];

    act(() => result.current[1](() => "hello"));
    act(() => result.current[1](null));
    rerender();

    expect(result.current[0]).toBeNull();
    expect(result.current[1]).toBe(firstSetter);
  });
});
