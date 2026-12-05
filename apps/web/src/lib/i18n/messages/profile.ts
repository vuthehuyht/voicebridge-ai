import type { LocaleMessages } from "../types";

export type ProfileMessageKey =
  | "avatar.errInvalidType"
  | "avatar.errMaxSize"
  | "avatar.uploadSuccess"
  | "avatar.uploadError"
  | "avatar.chooseNewAria"
  | "avatar.title"
  | "avatar.subtitle"
  | "avatar.uploadingBtn"
  | "avatar.uploadBtn"
  | "basic.errMinName"
  | "basic.errPhoneE164"
  | "basic.saveSuccess"
  | "basic.saveError"
  | "basic.title"
  | "basic.subtitle"
  | "basic.fullNameLabel"
  | "basic.phoneLabel"
  | "basic.timezoneLabel"
  | "basic.bioLabel"
  | "basic.bioPlaceholder"
  | "basic.savingBtn"
  | "basic.saveBtn"
  | "billingInfo.errTaxCode"
  | "billingInfo.saveSuccess"
  | "billingInfo.saveError"
  | "billingInfo.title"
  | "billingInfo.subtitle"
  | "billingInfo.companyNameLabel"
  | "billingInfo.companyNamePlaceholder"
  | "billingInfo.taxCodeLabel"
  | "billingInfo.taxCodePlaceholder"
  | "billingInfo.companyAddressLabel"
  | "billingInfo.companyAddressPlaceholder"
  | "billingInfo.savingBtn"
  | "billingInfo.saveBtn"
  | "password.errOldRequired"
  | "password.errNewSpaces"
  | "password.errNewAscii"
  | "password.errNewMinLength"
  | "password.errNewComplexity"
  | "password.errNewSameAsOld"
  | "password.errConfirmMismatch"
  | "password.saveSuccess"
  | "password.saveError"
  | "password.title"
  | "password.subtitle"
  | "password.hideBtn"
  | "password.showBtn"
  | "password.oldLabel"
  | "password.newLabel"
  | "password.confirmLabel"
  | "password.savingBtn"
  | "password.submitBtn"
  | "delete.errGeneric"
  | "delete.title"
  | "delete.descPrefix"
  | "delete.descSuffix"
  | "delete.bullet1Prefix"
  | "delete.bullet1Irreversible"
  | "delete.bullet1WalletSuffix"
  | "delete.bullet2Prefix"
  | "delete.bullet2Days"
  | "delete.bullet2Suffix"
  | "delete.bullet3Prefix"
  | "delete.bullet3Highlight"
  | "delete.openBtn"
  | "delete.modalTitle"
  | "delete.modalCloseAria"
  | "delete.modalPara1Prefix"
  | "delete.modalPara1Suffix"
  | "delete.modalPara2Prefix"
  | "delete.modalPara2Days"
  | "delete.modalPara2Middle"
  | "delete.modalPara2Highlight"
  | "delete.confirmLabelPrefix"
  | "delete.confirmLabelSuffix"
  | "delete.passwordLabel"
  | "delete.passwordPlaceholder"
  | "delete.cancelBtn"
  | "delete.deletingBtn"
  | "delete.confirmBtn"
  | "prefs.errMaxTargets"
  | "prefs.errMinTargets"
  | "prefs.saveSuccess"
  | "prefs.saveError"
  | "prefs.title"
  | "prefs.subtitle"
  | "prefs.sourceLangLabel"
  | "prefs.vadLabel"
  | "prefs.vadLow"
  | "prefs.vadMedium"
  | "prefs.vadHigh"
  | "prefs.subtitleModeLabel"
  | "prefs.modeBilingual"
  | "prefs.modeTargetOnly"
  | "prefs.targetLangsLabel"
  | "prefs.selectedCount"
  | "prefs.savingBtn"
  | "prefs.saveBtn"
  | "prefs.langViLabel"
  | "profilePage.loadError"
  | "profilePage.backToStudio"
  | "profilePage.title"
  | "profilePage.subtitle"
  | "profilePage.walletBalanceLabel"
  | "profilePage.loading"
  | "profilePage.loadErrorHeading"
  | "profilePage.retryBtn"
  | "settingsPage.loadError"
  | "settingsPage.backToStudio"
  | "settingsPage.title"
  | "settingsPage.subtitle"
  | "settingsPage.loading"
  | "settingsPage.loadErrorHeading"
  | "settingsPage.retryBtn";

export const profileMessages: LocaleMessages<ProfileMessageKey> = {
  vi: {
    "avatar.errInvalidType": "Chỉ hỗ trợ ảnh định dạng JPG, PNG hoặc WebP.",
    "avatar.errMaxSize": "Dung lượng ảnh đại diện không được vượt quá 2MB.",
    "avatar.uploadSuccess": "Đã cập nhật ảnh đại diện thành công.",
    "avatar.uploadError": "Không thể tải ảnh đại diện. Vui lòng thử lại.",
    "avatar.chooseNewAria": "Chọn ảnh đại diện mới",
    "avatar.title": "Ảnh đại diện",
    "avatar.subtitle": "Hỗ trợ JPG, PNG, WebP. Dung lượng tối đa 2MB.",
    "avatar.uploadingBtn": "Đang tải lên...",
    "avatar.uploadBtn": "Tải ảnh mới",

    "basic.errMinName": "Họ và tên phải có ít nhất 2 ký tự.",
    "basic.errPhoneE164": "Số điện thoại phải theo chuẩn quốc tế E.164 (ví dụ: +84901234567).",
    "basic.saveSuccess": "Đã lưu thông tin cá nhân.",
    "basic.saveError": "Không thể cập nhật thông tin cá nhân. Vui lòng thử lại.",
    "basic.title": "Thông tin cá nhân",
    "basic.subtitle": "Tên hiển thị, số điện thoại liên hệ và múi giờ làm việc mặc định.",
    "basic.fullNameLabel": "Họ và tên",
    "basic.phoneLabel": "Số điện thoại (E.164)",
    "basic.timezoneLabel": "Múi giờ",
    "basic.bioLabel": "Giới thiệu ngắn",
    "basic.bioPlaceholder": "Ví dụ: Điều phối viên hội thảo công nghệ quốc tế...",
    "basic.savingBtn": "Đang lưu...",
    "basic.saveBtn": "Lưu thông tin",

    "billingInfo.errTaxCode":
      "Mã số thuế phải gồm 10 hoặc 13 chữ số (ví dụ: 0101234567 hoặc 0101234567-001).",
    "billingInfo.saveSuccess": "Đã lưu thông tin xuất hóa đơn VAT.",
    "billingInfo.saveError": "Không thể lưu thông tin hóa đơn VAT. Vui lòng thử lại.",
    "billingInfo.title": "Thông tin doanh nghiệp & hóa đơn VAT",
    "billingInfo.subtitle":
      "Tự động gắn vào biên lai thanh toán PDF khi nạp tiền hoặc gia hạn gói.",
    "billingInfo.companyNameLabel": "Tên công ty / Tổ chức",
    "billingInfo.companyNamePlaceholder": "Công ty Cổ phần VoiceBridge Việt Nam",
    "billingInfo.taxCodeLabel": "Mã số thuế",
    "billingInfo.taxCodePlaceholder": "0101234567 hoặc 0101234567-001",
    "billingInfo.companyAddressLabel": "Địa chỉ xuất hóa đơn",
    "billingInfo.companyAddressPlaceholder": "Số 123 Nguyễn Huệ, Quận 1, TP. Hồ Chí Minh",
    "billingInfo.savingBtn": "Đang lưu...",
    "billingInfo.saveBtn": "Lưu thông tin VAT",

    "password.errOldRequired": "Vui lòng nhập mật khẩu hiện tại.",
    "password.errNewSpaces": "Mật khẩu mới không được chứa khoảng trắng ở đầu hoặc cuối.",
    "password.errNewAscii":
      "Mật khẩu mới chỉ được dùng ký tự không dấu (tắt bộ gõ tiếng Việt khi nhập).",
    "password.errNewMinLength": "Mật khẩu mới phải có tối thiểu 8 ký tự.",
    "password.errNewComplexity":
      "Mật khẩu mới cần có ít nhất 1 chữ hoa, 1 chữ thường, 1 chữ số và 1 ký tự đặc biệt.",
    "password.errNewSameAsOld": "Mật khẩu mới phải khác mật khẩu hiện tại.",
    "password.errConfirmMismatch": "Xác nhận mật khẩu mới không khớp.",
    "password.saveSuccess": "Đã đổi mật khẩu thành công.",
    "password.saveError": "Không thể đổi mật khẩu lúc này. Vui lòng thử lại.",
    "password.title": "Đổi mật khẩu",
    "password.subtitle": "Sử dụng mật khẩu mạnh để bảo vệ tài khoản Host và số dư ví.",
    "password.hideBtn": "Ẩn mật khẩu",
    "password.showBtn": "Hiện mật khẩu",
    "password.oldLabel": "Mật khẩu hiện tại",
    "password.newLabel": "Mật khẩu mới",
    "password.confirmLabel": "Xác nhận mật khẩu mới",
    "password.savingBtn": "Đang cập nhật...",
    "password.submitBtn": "Đổi mật khẩu",

    "delete.errGeneric": "Không thể xóa tài khoản lúc này. Vui lòng thử lại sau.",
    "delete.title": "Vùng nguy hiểm — Xóa tài khoản (GDPR/PDPA)",
    "delete.descPrefix": "Xóa vĩnh viễn tài khoản",
    "delete.descSuffix":
      ", thu hồi toàn bộ phiên đăng nhập và ẩn danh dữ liệu cá nhân. Sổ cái kế toán giao dịch được lưu ẩn danh theo quy định thuế.",
    "delete.bullet1Prefix": "Hành động này",
    "delete.bullet1Irreversible": "không thể hoàn tác",
    "delete.bullet1WalletSuffix": " và số dư ví hiện tại ({walletBalance}) sẽ không thể tiếp tục sử dụng.",
    "delete.bullet2Prefix": "Sau khi xóa, bạn cần chờ",
    "delete.bullet2Days": "7 ngày",
    "delete.bullet2Suffix": "mới có thể tạo lại tài khoản mới bằng email này.",
    "delete.bullet3Prefix": "Tài khoản đăng ký lại bằng email cũ sẽ",
    "delete.bullet3Highlight": "không nhận các quyền lợi/ưu đãi chào mừng dành cho tài khoản mới",
    "delete.openBtn": "Xóa tài khoản",
    "delete.modalTitle": "Xác nhận xóa tài khoản vĩnh viễn",
    "delete.modalCloseAria": "Đóng hộp thoại xóa tài khoản",
    "delete.modalPara1Prefix": "Tài khoản",
    "delete.modalPara1Suffix":
      "sẽ bị xóa khỏi hệ thống xác thực và ẩn danh hoàn toàn dữ liệu cá nhân.",
    "delete.modalPara2Prefix": "Bạn phải chờ",
    "delete.modalPara2Days": "7 ngày",
    "delete.modalPara2Middle": "mới có thể đăng ký lại từ email này, và tài khoản mới sẽ",
    "delete.modalPara2Highlight": "không nhận quyền lợi/khuyến mãi tài khoản mới",
    "delete.confirmLabelPrefix": "Nhập",
    "delete.confirmLabelSuffix": "để xác nhận xóa tài khoản",
    "delete.passwordLabel": "Mật khẩu hiện tại",
    "delete.passwordPlaceholder": "Nhập mật khẩu hiện tại để xác thực",
    "delete.cancelBtn": "Hủy",
    "delete.deletingBtn": "Đang xóa tài khoản...",
    "delete.confirmBtn": "Xóa vĩnh viễn tài khoản",

    "prefs.errMaxTargets": "Chỉ được chọn tối đa 10 ngôn ngữ đích mặc định.",
    "prefs.errMinTargets": "Vui lòng chọn ít nhất 1 ngôn ngữ đích mặc định.",
    "prefs.saveSuccess": "Đã lưu cấu hình dịch thuật mặc định.",
    "prefs.saveError": "Không thể lưu cài đặt dịch thuật. Vui lòng thử lại.",
    "prefs.title": "Cài đặt dịch thuật mặc định",
    "prefs.subtitle": "Tự động điền sẵn khi tạo phòng mới (tối đa 10 ngôn ngữ đích).",
    "prefs.sourceLangLabel": "Ngôn ngữ nguồn mặc định",
    "prefs.vadLabel": "Độ nhạy nhận diện giọng nói (VAD)",
    "prefs.vadLow": "Thấp (lọc nhiễu mạnh)",
    "prefs.vadMedium": "Trung bình (khuyên dùng)",
    "prefs.vadHigh": "Cao (bắt giọng nhỏ)",
    "prefs.subtitleModeLabel": "Hiển thị phụ đề",
    "prefs.modeBilingual": "Song ngữ (gốc + dịch)",
    "prefs.modeTargetOnly": "Đơn ngữ (chỉ bản dịch)",
    "prefs.targetLangsLabel": "Ngôn ngữ đích mặc định",
    "prefs.selectedCount": "Đã chọn {count}/10",
    "prefs.savingBtn": "Đang lưu...",
    "prefs.saveBtn": "Lưu cài đặt dịch",
    "prefs.langViLabel": "Tiếng Việt (vi-VN)",

    "profilePage.loadError": "Không thể tải thông tin hồ sơ cá nhân.",
    "profilePage.backToStudio": "Quay lại Host Studio",
    "profilePage.title": "Hồ sơ cá nhân",
    "profilePage.subtitle":
      "Quản lý ảnh đại diện, thông tin cá nhân, thông tin hóa đơn VAT và mật khẩu tài khoản.",
    "profilePage.walletBalanceLabel": "Số dư ví hiện tại",
    "profilePage.loading": "Đang tải hồ sơ cá nhân...",
    "profilePage.loadErrorHeading": "Không thể tải dữ liệu hồ sơ",
    "profilePage.retryBtn": "Thử lại",

    "settingsPage.loadError": "Không thể tải cấu hình cài đặt.",
    "settingsPage.backToStudio": "Quay lại Host Studio",
    "settingsPage.title": "Cài đặt",
    "settingsPage.subtitle":
      "Thiết lập ngôn ngữ dịch thuật mặc định, độ nhạy nhận diện giọng nói và cách hiển thị phụ đề cho các phòng họp mới.",
    "settingsPage.loading": "Đang tải cài đặt...",
    "settingsPage.loadErrorHeading": "Không thể tải dữ liệu cài đặt",
    "settingsPage.retryBtn": "Thử lại",
  },
  en: {
    "avatar.errInvalidType": "Only JPG, PNG, or WebP images are supported.",
    "avatar.errMaxSize": "Avatar image size must not exceed 2MB.",
    "avatar.uploadSuccess": "Avatar updated successfully.",
    "avatar.uploadError": "Unable to upload avatar. Please try again.",
    "avatar.chooseNewAria": "Choose a new avatar",
    "avatar.title": "Avatar",
    "avatar.subtitle": "Supports JPG, PNG, WebP. Maximum size 2MB.",
    "avatar.uploadingBtn": "Uploading...",
    "avatar.uploadBtn": "Upload new photo",

    "basic.errMinName": "Full name must be at least 2 characters.",
    "basic.errPhoneE164": "Phone number must follow international E.164 format (e.g. +84901234567).",
    "basic.saveSuccess": "Personal information saved.",
    "basic.saveError": "Unable to update personal information. Please try again.",
    "basic.title": "Personal information",
    "basic.subtitle": "Display name, contact phone number, and default working timezone.",
    "basic.fullNameLabel": "Full name",
    "basic.phoneLabel": "Phone number (E.164)",
    "basic.timezoneLabel": "Timezone",
    "basic.bioLabel": "Short bio",
    "basic.bioPlaceholder": "e.g. International tech conference coordinator...",
    "basic.savingBtn": "Saving...",
    "basic.saveBtn": "Save changes",

    "billingInfo.errTaxCode":
      "Tax ID must be 10 or 13 digits (e.g. 0101234567 or 0101234567-001).",
    "billingInfo.saveSuccess": "VAT billing information saved.",
    "billingInfo.saveError": "Unable to save VAT billing information. Please try again.",
    "billingInfo.title": "Company & VAT billing details",
    "billingInfo.subtitle":
      "Automatically included on PDF payment receipts for top-ups and plan renewals.",
    "billingInfo.companyNameLabel": "Company / Organization name",
    "billingInfo.companyNamePlaceholder": "VoiceBridge Vietnam JSC",
    "billingInfo.taxCodeLabel": "Tax ID",
    "billingInfo.taxCodePlaceholder": "0101234567 or 0101234567-001",
    "billingInfo.companyAddressLabel": "Billing address",
    "billingInfo.companyAddressPlaceholder": "123 Nguyen Hue, District 1, Ho Chi Minh City",
    "billingInfo.savingBtn": "Saving...",
    "billingInfo.saveBtn": "Save VAT details",

    "password.errOldRequired": "Please enter your current password.",
    "password.errNewSpaces": "New password must not start or end with spaces.",
    "password.errNewAscii": "New password must use ASCII characters only.",
    "password.errNewMinLength": "New password must be at least 8 characters.",
    "password.errNewComplexity":
      "New password must include at least 1 uppercase letter, 1 lowercase letter, 1 number, and 1 special character.",
    "password.errNewSameAsOld": "New password must be different from your current password.",
    "password.errConfirmMismatch": "New password confirmation does not match.",
    "password.saveSuccess": "Password changed successfully.",
    "password.saveError": "Unable to change password right now. Please try again.",
    "password.title": "Change password",
    "password.subtitle": "Use a strong password to protect your Host account and wallet balance.",
    "password.hideBtn": "Hide passwords",
    "password.showBtn": "Show passwords",
    "password.oldLabel": "Current password",
    "password.newLabel": "New password",
    "password.confirmLabel": "Confirm new password",
    "password.savingBtn": "Updating...",
    "password.submitBtn": "Change password",

    "delete.errGeneric": "Unable to delete account right now. Please try again later.",
    "delete.title": "Danger Zone — Delete Account (GDPR/PDPA)",
    "delete.descPrefix": "Permanently delete account",
    "delete.descSuffix":
      ", revoke all active sessions, and anonymize personal data. Financial ledger records remain anonymized for tax compliance.",
    "delete.bullet1Prefix": "This action",
    "delete.bullet1Irreversible": "cannot be undone",
    "delete.bullet1WalletSuffix": " and your current wallet balance ({walletBalance}) can no longer be used.",
    "delete.bullet2Prefix": "After deletion, you must wait",
    "delete.bullet2Days": "7 days",
    "delete.bullet2Suffix": "before creating a new account with this email.",
    "delete.bullet3Prefix": "Re-registering with the same email will",
    "delete.bullet3Highlight": "not qualify for new-account welcome perks or promos",
    "delete.openBtn": "Delete account",
    "delete.modalTitle": "Confirm permanent account deletion",
    "delete.modalCloseAria": "Close delete account dialog",
    "delete.modalPara1Prefix": "Account",
    "delete.modalPara1Suffix":
      "will be removed from authentication and all personal data will be permanently anonymized.",
    "delete.modalPara2Prefix": "You must wait",
    "delete.modalPara2Days": "7 days",
    "delete.modalPara2Middle": "before re-registering with this email, and the new account will",
    "delete.modalPara2Highlight": "not receive new-account perks or promos",
    "delete.confirmLabelPrefix": "Type",
    "delete.confirmLabelSuffix": "to confirm account deletion",
    "delete.passwordLabel": "Current password",
    "delete.passwordPlaceholder": "Enter your current password",
    "delete.cancelBtn": "Cancel",
    "delete.deletingBtn": "Deleting account...",
    "delete.confirmBtn": "Permanently delete account",

    "prefs.errMaxTargets": "You can select up to 10 default target languages.",
    "prefs.errMinTargets": "Please select at least 1 default target language.",
    "prefs.saveSuccess": "Default translation preferences saved.",
    "prefs.saveError": "Unable to save translation preferences. Please try again.",
    "prefs.title": "Default translation preferences",
    "prefs.subtitle": "Pre-filled when creating new rooms (up to 10 target languages).",
    "prefs.sourceLangLabel": "Default source language",
    "prefs.vadLabel": "Voice Activity Detection (VAD) sensitivity",
    "prefs.vadLow": "Low (strong noise filtering)",
    "prefs.vadMedium": "Medium (recommended)",
    "prefs.vadHigh": "High (captures soft speech)",
    "prefs.subtitleModeLabel": "Subtitle display",
    "prefs.modeBilingual": "Bilingual (source + translation)",
    "prefs.modeTargetOnly": "Target only (translation only)",
    "prefs.targetLangsLabel": "Default target languages",
    "prefs.selectedCount": "Selected {count}/10",
    "prefs.savingBtn": "Saving...",
    "prefs.saveBtn": "Save preferences",
    "prefs.langViLabel": "Vietnamese (vi-VN)",

    "profilePage.loadError": "Unable to load profile details.",
    "profilePage.backToStudio": "Back to Host Studio",
    "profilePage.title": "Personal Profile",
    "profilePage.subtitle":
      "Manage your avatar, personal details, VAT billing information, and account password.",
    "profilePage.walletBalanceLabel": "Current wallet balance",
    "profilePage.loading": "Loading personal profile...",
    "profilePage.loadErrorHeading": "Unable to load profile data",
    "profilePage.retryBtn": "Retry",

    "settingsPage.loadError": "Unable to load settings.",
    "settingsPage.backToStudio": "Back to Host Studio",
    "settingsPage.title": "Settings",
    "settingsPage.subtitle":
      "Configure default translation languages, VAD sensitivity, and subtitle display for new rooms.",
    "settingsPage.loading": "Loading settings...",
    "settingsPage.loadErrorHeading": "Unable to load settings data",
    "settingsPage.retryBtn": "Retry",
  },
};
