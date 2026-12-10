import type { LocaleMessages } from "../types";

export type CommonMessageKey =
  | "languageSwitcher.ariaLabel"
  | "languageSwitcher.viLabel"
  | "languageSwitcher.enLabel"
  | "footer.tagline"
  | "footer.badgeRealtime"
  | "footer.badgeCapacity"
  | "footer.sectionProduct"
  | "footer.productRealtime"
  | "footer.productPricing"
  | "footer.productTranscripts"
  | "footer.sectionSupport"
  | "footer.helpCenter"
  | "footer.sectionLegal"
  | "footer.terms"
  | "footer.privacy"
  | "footer.gdpr"
  | "footer.bottomNote"
  | "header.openMenuAria"
  | "header.menuAria"
  | "header.profile"
  | "header.settings"
  | "header.billing"
  | "header.adminPortal"
  | "header.logout"
  | "header.logoutAll"
  | "header.logoutAllTitle"
  | "header.logoutAllConfirm"
  | "header.logoutError"
  | "actions.retry"
  | "actions.close"
  | "actions.save"
  | "actions.cancel"
  | "actions.loading";

export const commonMessages: LocaleMessages<CommonMessageKey> = {
  vi: {
    "languageSwitcher.ariaLabel": "Chọn ngôn ngữ giao diện",
    "languageSwitcher.viLabel": "Tiếng Việt",
    "languageSwitcher.enLabel": "English",
    "footer.tagline":
      "Phiên dịch giọng nói trực tiếp cho hội thảo, cuộc họp và sự kiện. Người nghe chỉ cần quét mã QR.",
    "footer.badgeRealtime": "Máy chủ tại Singapore · Trực tiếp",
    "footer.badgeCapacity": "10 ngôn ngữ · 1.000 người nghe",
    "footer.sectionProduct": "Sản phẩm",
    "footer.productRealtime": "Phiên dịch trực tiếp",
    "footer.productPricing": "Bảng giá & gói cước",
    "footer.productTranscripts": "Biên bản & tóm tắt AI",
    "footer.sectionSupport": "Hỗ trợ",
    "footer.helpCenter": "Trung tâm trợ giúp",
    "footer.sectionLegal": "Pháp lý & bảo mật",
    "footer.terms": "Điều khoản sử dụng",
    "footer.privacy": "Chính sách bảo mật",
    "footer.gdpr": "Mã hóa TLS & tuân thủ GDPR",
    "footer.bottomNote":
      "Phụ đề và giọng đọc bản dịch · Tính cước minh bạch theo từng giây.",
    "header.openMenuAria": "Mở menu tài khoản",
    "header.menuAria": "Menu tài khoản",
    "header.profile": "Hồ sơ cá nhân",
    "header.settings": "Cài đặt",
    "header.billing": "Thanh toán & gói Credit",
    "header.adminPortal": "Cổng quản trị (Admin)",
    "header.logout": "Đăng xuất",
    "header.logoutAll": "Đăng xuất mọi thiết bị",
    "header.logoutAllTitle": "Đăng xuất khỏi tất cả thiết bị",
    "header.logoutAllConfirm":
      "Đăng xuất khỏi tất cả thiết bị? Mọi phiên đang mở sẽ bị đóng.",
    "header.logoutError": "Không thể đăng xuất lúc này. Vui lòng thử lại.",
    "actions.retry": "Thử lại",
    "actions.close": "Đóng",
    "actions.save": "Lưu",
    "actions.cancel": "Hủy",
    "actions.loading": "Đang tải...",
  },
  en: {
    "languageSwitcher.ariaLabel": "Select interface language",
    "languageSwitcher.viLabel": "Tiếng Việt",
    "languageSwitcher.enLabel": "English",
    "footer.tagline":
      "Live speech translation for conferences, meetings and events. Listeners just scan a QR code.",
    "footer.badgeRealtime": "Hosted in Singapore · Live",
    "footer.badgeCapacity": "10 languages · 1,000 listeners",
    "footer.sectionProduct": "Product",
    "footer.productRealtime": "Live Translation",
    "footer.productPricing": "Pricing & Plans",
    "footer.productTranscripts": "Transcripts & AI Summary",
    "footer.sectionSupport": "Support",
    "footer.helpCenter": "Help Center",
    "footer.sectionLegal": "Legal & Security",
    "footer.terms": "Terms of Service",
    "footer.privacy": "Privacy Policy",
    "footer.gdpr": "TLS Encryption & GDPR Compliant",
    "footer.bottomNote":
      "Translated subtitles and voice · Transparent per-second billing.",
    "header.openMenuAria": "Open account menu",
    "header.menuAria": "Account menu",
    "header.profile": "Profile",
    "header.settings": "Settings",
    "header.billing": "Billing & Credit Packs",
    "header.adminPortal": "Admin Portal",
    "header.logout": "Sign out",
    "header.logoutAll": "Sign out all devices",
    "header.logoutAllTitle": "Sign out from all devices",
    "header.logoutAllConfirm":
      "Sign out from all devices? All active sessions will be closed.",
    "header.logoutError": "Unable to sign out right now. Please try again.",
    "actions.retry": "Retry",
    "actions.close": "Close",
    "actions.save": "Save",
    "actions.cancel": "Cancel",
    "actions.loading": "Loading...",
  },
};
