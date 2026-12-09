import { ImageResponse } from "next/og";
import { homeMessages } from "@/lib/i18n/messages/home";

// Rendered once at build time, so it ships as a plain PNG in the static export.
export const dynamic = "force-static";
export const alt = "VoiceBridge AI — live speech translation";
export const size = { width: 1200, height: 630 };
export const contentType = "image/png";

// English only: the default OG font has no Vietnamese diacritics.
const tagline = homeMessages.en["meta.ogTagline"];

export default function OpengraphImage() {
  return new ImageResponse(
    (
      <div
        style={{
          width: "100%",
          height: "100%",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          padding: "80px",
          background: "linear-gradient(135deg, #312e81 0%, #4f46e5 55%, #0891b2 100%)",
          color: "#ffffff",
          fontFamily: "sans-serif",
        }}
      >
        <div style={{ display: "flex", alignItems: "center", gap: "20px" }}>
          <div
            style={{
              width: "72px",
              height: "72px",
              borderRadius: "20px",
              background: "rgba(255,255,255,0.18)",
              display: "flex",
              alignItems: "center",
              justifyContent: "center",
              fontSize: "40px",
              fontWeight: 800,
            }}
          >
            VB
          </div>
          <div style={{ fontSize: "40px", fontWeight: 800 }}>VoiceBridge AI</div>
        </div>
        <div style={{ marginTop: "48px", fontSize: "64px", fontWeight: 800, lineHeight: 1.15, maxWidth: "980px" }}>
          {tagline}
        </div>
      </div>
    ),
    size
  );
}
