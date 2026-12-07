import type { Metadata } from "next";
import { SiteFooter } from "@/components/layout/site-footer";
import { homeMessages } from "@/lib/i18n/messages/home";
import { I18nProvider } from "@/lib/i18n/provider";
import { resolveSiteUrl } from "@/lib/seo/site-url";
import "./globals.css";

const siteUrl = resolveSiteUrl();

// Defaults for every route; metadataBase lives here so the root opengraph-image resolves
// to an absolute URL on all pages, not only on "/". The default title is the bare brand so
// pages without their own metadata do not duplicate the landing page title.
export const metadata: Metadata = {
  ...(siteUrl ? { metadataBase: siteUrl } : {}),
  title: "VoiceBridge AI",
  description: homeMessages.vi["meta.description"],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="vi" suppressHydrationWarning>
      <body
        className="flex min-h-screen flex-col bg-background font-sans text-foreground antialiased"
        suppressHydrationWarning
      >
        <I18nProvider>
          <div className="flex flex-1 flex-col">{children}</div>
          <SiteFooter />
        </I18nProvider>
      </body>
    </html>
  );
}
