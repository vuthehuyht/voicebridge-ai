import { describe, expect, it } from "vitest";
import { HOME_FAQ_KEYS, homeMessages, type HomeMessageKey } from "./home";

function extractPlaceholders(text: string): string[] {
  return Array.from(text.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

describe("homeMessages", () => {
  it("has identical non-empty keys and placeholders in vi and en", () => {
    const viKeys = Object.keys(homeMessages.vi).sort();
    const enKeys = Object.keys(homeMessages.en).sort();
    expect(viKeys).toEqual(enKeys);
    for (const key of viKeys) {
      const k = key as HomeMessageKey;
      expect(homeMessages.vi[k].trim().length, `Empty vi key: ${key}`).toBeGreaterThan(0);
      expect(homeMessages.en[k].trim().length, `Empty en key: ${key}`).toBeGreaterThan(0);
      expect(extractPlaceholders(homeMessages.en[k]), `Placeholder mismatch: ${key}`).toEqual(
        extractPlaceholders(homeMessages.vi[k])
      );
    }
  });

  it("keeps demo lines identical across locales and pins the 1-on-1 CTA", () => {
    for (const lang of ["en", "vi", "ja", "ko"]) {
      for (const n of [1, 2, 3]) {
        const k = `demo.line.${lang}.${n}` as HomeMessageKey;
        expect(homeMessages.vi[k]).toBeTruthy();
        expect(homeMessages.en[k]).toBe(homeMessages.vi[k]);
      }
    }
    expect(homeMessages.vi["hero.ctaPrimary"]).toBe("Thử miễn phí cuộc họp 1-1");
    expect(homeMessages.en["hero.ctaPrimary"]).toBe("Try a free 1-on-1 meeting");
  });

  it("contains no technical jargon in either locale", () => {
    const all = [...Object.values(homeMessages.vi), ...Object.values(homeMessages.en)].join(" ");
    expect(all).not.toMatch(/\d+\s?ms\b|Transcribe|Polly|Azure|Speech-to-Speech|\bSTT\b|\bTTS\b/);
  });

  it("lists five FAQ entries whose keys exist in the dictionary", () => {
    expect(HOME_FAQ_KEYS).toHaveLength(5);
    for (const { q, a } of HOME_FAQ_KEYS) {
      expect(homeMessages.vi[q]).toBeTruthy();
      expect(homeMessages.vi[a]).toBeTruthy();
    }
  });

  it("does not promise unbuilt features (scheduled rooms, logo branding) and flags passcode as Pro+", () => {
    const vi = Object.values(homeMessages.vi).join(" ");
    const en = Object.values(homeMessages.en).join(" ");
    expect(vi).not.toMatch(/logo|lịch/i);
    expect(en).not.toMatch(/logo|schedul/i);
    expect(homeMessages.vi["scenarios.partner.step1Desc"]).toMatch(/gói Pro trở lên/);
    expect(homeMessages.vi["features.qr.desc"]).toMatch(/gói Pro trở lên/);
    expect(homeMessages.vi["faq.a5"]).toMatch(/gói Pro trở lên/);
  });

  it("does not claim per-language listener counts (the host studio shows one total)", () => {
    expect(homeMessages.vi["scenarios.launch.step3Desc"]).not.toMatch(/từng ngôn ngữ/);
    expect(homeMessages.en["scenarios.launch.step3Desc"]).not.toMatch(/each language/);
  });

  it("states the Free plan's one-time 200 Credit trial with its 30-day expiry", () => {
    expect(homeMessages.vi["pricing.free.f4"]).toMatch(/200 Credit.*1 lần.*30 ngày/);
    expect(homeMessages.en["pricing.free.f4"]).toMatch(/200 trial Credits.*one-time.*30 days/);
  });
});
