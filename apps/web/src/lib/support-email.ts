const DEFAULT_SUPPORT_EMAIL = "support@voicebridge.ai";

export function getSupportEmail(): string {
  const configured = process.env.NEXT_PUBLIC_SUPPORT_EMAIL?.trim();
  return configured ? configured : DEFAULT_SUPPORT_EMAIL;
}
