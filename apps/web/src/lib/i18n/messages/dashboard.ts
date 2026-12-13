import type { LocaleMessages } from "../types";

export type DashboardMessageKey =
  | "skeleton.loading"
  | "wallet.availableBalance"
  | "wallet.planBadge"
  | "wallet.estBroadcast"
  | "wallet.estOneOnOne"
  | "wallet.bucketsAria"
  | "wallet.promoTitle"
  | "wallet.planTitle"
  | "wallet.topupTitle"
  | "wallet.promoLabel"
  | "wallet.promoExpiry"
  | "wallet.planLabel"
  | "wallet.planReset"
  | "wallet.topupLabel"
  | "wallet.noExpiry"
  | "wallet.lowBalanceTitle"
  | "wallet.lowBalanceDesc"
  | "wallet.quickTopupBtn"
  | "wallet.autoTopupDesc"
  | "wallet.deductionPriority"
  | "wallet.upgradePlanLink"
  | "wallet.manageWalletLink"
  | "wallet.modalTitle"
  | "wallet.modalCloseAria"
  | "wallet.bonusHint"
  | "wallet.tabStripe"
  | "wallet.tabVietqr"
  | "wallet.selectPackLabel"
  | "wallet.stripeTitle"
  | "wallet.stripeDescPrefix"
  | "wallet.stripeDescMiddle"
  | "wallet.stripeDescSuffix"
  | "wallet.vietqrRatePrefix"
  | "wallet.vietqrHint"
  | "wallet.vietqrReadyDesc"
  | "wallet.confirmTopupBtn"
  | "createRoom.langViLabel"
  | "createRoom.langViShort"
  | "createRoom.errNoTarget"
  | "createRoom.errShortPasscode"
  | "createRoom.title"
  | "createRoom.subtitle"
  | "createRoom.limitHint"
  | "createRoom.selectedCount"
  | "createRoom.roomTitleLabel"
  | "createRoom.roomTitlePlaceholder"
  | "createRoom.sourceLangLabel"
  | "createRoom.roomModeLabel"
  | "createRoom.broadcastTitle"
  | "createRoom.broadcastActiveDesc"
  | "createRoom.broadcastLockedDesc"
  | "createRoom.oneOnOneTitle"
  | "createRoom.oneOnOneDesc"
  | "createRoom.targetLangsLabel"
  | "createRoom.passcodeLabel"
  | "createRoom.passcodePlaceholderEnabled"
  | "createRoom.passcodePlaceholderLocked"
  | "createRoom.allowDownloadLabel"
  | "createRoom.submitBtn"
  | "recent.title"
  | "recent.subtitle"
  | "recent.searchPlaceholder"
  | "recent.searchAria"
  | "recent.filterAria"
  | "recent.filterAll"
  | "recent.filterLive"
  | "recent.filterEnded"
  | "recent.emptyTitle"
  | "recent.emptyDesc"
  | "recent.colRoom"
  | "recent.colMode"
  | "recent.colLangs"
  | "recent.colStatus"
  | "recent.colDuration"
  | "recent.colCost"
  | "recent.colActions"
  | "recent.rejoinBtn"
  | "recent.historyAiBtn"
  | "page.syncAccountError"
  | "page.topupQueuedNotice"
  | "page.topupCheckoutError"
  | "page.autoTopupNotice"
  | "page.statusOn"
  | "page.statusOff"
  | "page.defaultRoomTitle"
  | "page.createRoomError"
  | "page.greeting"
  | "page.subtitle"
  | "page.retryBtn"
  | "page.closeBtn";

export const dashboardMessages: LocaleMessages<DashboardMessageKey> = {
  vi: {
    "skeleton.loading": "Đang tải không gian làm việc...",
    "wallet.availableBalance": "Số dư ví khả dụng",
    "wallet.planBadge": "Gói {planName}",
    "wallet.estBroadcast": "Ước tính ~{minutes} phút Broadcast (100 người nghe)",
    "wallet.estOneOnOne": "Ước tính ~{minutes} phút 1-on-1 (2 người)",
    "wallet.bucketsAria": "Phân bổ 3 ngăn Credit",
    "wallet.promoTitle": "Khuyến mãi: {amount}",
    "wallet.planTitle": "Gói tháng: {amount}",
    "wallet.topupTitle": "Nạp thêm: {amount}",
    "wallet.promoLabel": "Khuyến mãi",
    "wallet.promoExpiry": "HSD {date}",
    "wallet.planLabel": "Gói tháng",
    "wallet.planReset": "Reset {date}",
    "wallet.topupLabel": "Nạp thêm",
    "wallet.noExpiry": "Không hết hạn",
    "wallet.lowBalanceTitle": "Số dư dưới {threshold}",
    "wallet.lowBalanceDesc": "Vui lòng nạp thêm để tránh gián đoạn khi đang phát trực tiếp.",
    "wallet.quickTopupBtn": "Nạp tiền nhanh (Stripe / VietQR)",
    "wallet.autoTopupDesc": "Tự động nạp {amount} khi số dư < {threshold}",
    "wallet.deductionPriority": "Ưu tiên trừ: Khuyến mãi → Gói → Nạp thêm",
    "wallet.upgradePlanLink": "Nâng gói & Billing →",
    "wallet.manageWalletLink": "Quản lý gói & ví →",
    "wallet.modalTitle": "Nạp tiền vào ví Host",
    "wallet.modalCloseAria": "Đóng modal nạp tiền",
    "wallet.bonusHint": "Gói {planName} được tặng thêm +{bonusPct}% Credit khi nạp lẻ",
    "wallet.tabStripe": "Thẻ quốc tế (Stripe)",
    "wallet.tabVietqr": "Chuyển khoản VietQR",
    "wallet.selectPackLabel": "Chọn gói nạp Credit (không hết hạn)",
    "wallet.stripeTitle": "Thanh toán bảo mật qua Stripe Checkout",
    "wallet.stripeDescPrefix": "Bạn thanh toán",
    "wallet.stripeDescMiddle": "và nhận",
    "wallet.stripeDescSuffix": "vào ngăn Nạp thêm ngay sau khi xác nhận.",
    "wallet.vietqrRatePrefix": "Quy đổi:",
    "wallet.vietqrHint": "Quét mã bằng app ngân hàng, ví tự động cộng Credit sau 3–5 giây.",
    "wallet.vietqrReadyDesc": "Bấm xác nhận để tạo mã VietQR động kèm nội dung chuyển khoản riêng cho giao dịch của bạn.",
    "wallet.confirmTopupBtn": "Xác nhận nạp {amount}",

    "createRoom.langViLabel": "Tiếng Việt (vi-VN)",
    "createRoom.langViShort": "Tiếng Việt",
    "createRoom.errNoTarget": "Vui lòng chọn ít nhất 1 ngôn ngữ đích.",
    "createRoom.errShortPasscode": "Mật khẩu phòng cần tối thiểu 4 ký tự.",
    "createRoom.title": "Tạo phòng dịch mới",
    "createRoom.subtitle": "Chọn chế độ, ngôn ngữ nguồn và tối đa {max} ngôn ngữ đích cho người nghe.",
    "createRoom.limitHint": "(Gói {plan}: tối đa {minutes} phút/phòng)",
    "createRoom.selectedCount": "Đã chọn {count}/{max} ngôn ngữ đích",
    "createRoom.roomTitleLabel": "Tên phòng họp (tùy chọn)",
    "createRoom.roomTitlePlaceholder": "Ví dụ: Hội nghị đối tác Q4 - Tokyo",
    "createRoom.sourceLangLabel": "Ngôn ngữ nguồn (Speaker)",
    "createRoom.roomModeLabel": "Chế độ phòng",
    "createRoom.broadcastTitle": "Broadcast (Hội trường / Webinar)",
    "createRoom.broadcastActiveDesc": "1 Host nói · Tối đa {maxListeners} người nghe qua QR · Từ 5 Cr/phút (+2 Cr/ngôn ngữ thêm)",
    "createRoom.broadcastLockedDesc": "1 Host nói · 100 – 1.000 người nghe qua QR · Mở khóa từ gói {plan}",
    "createRoom.oneOnOneTitle": "1-on-1 (Hội thoại 2 chiều)",
    "createRoom.oneOnOneDesc": "Phiên dịch song phương 2 người · 5 Cr/phút",
    "createRoom.targetLangsLabel": "Ngôn ngữ đích (chọn ít nhất 1, tối đa {max})",
    "createRoom.passcodeLabel": "Mật khẩu phòng (tùy chọn)",
    "createRoom.passcodePlaceholderEnabled": "Để trống nếu phòng mở công khai (tối thiểu 4 ký tự)",
    "createRoom.passcodePlaceholderLocked": "Nâng cấp gói PRO+ để đặt mật khẩu bảo vệ phòng",
    "createRoom.allowDownloadLabel": "Cho phép người nghe tải biên bản dịch (.TXT / .SRT)",
    "createRoom.submitBtn": "Tạo & mở phòng dịch ngay",

    "recent.title": "Phòng dịch gần đây",
    "recent.subtitle": "Theo dõi phiên đang chạy, thời lượng, chi phí và xem lại tóm tắt AI.",
    "recent.searchPlaceholder": "Tìm tên hoặc mã phòng...",
    "recent.searchAria": "Tìm kiếm phòng dịch",
    "recent.filterAria": "Lọc trạng thái phòng",
    "recent.filterAll": "Tất cả trạng thái",
    "recent.filterLive": "Đang LIVE",
    "recent.filterEnded": "Đã kết thúc",
    "recent.emptyTitle": "Chưa có phòng dịch nào",
    "recent.emptyDesc": "Hãy chọn ngôn ngữ đích và bấm \"Tạo & mở phòng dịch ngay\" ở phía trên.",
    "recent.colRoom": "Phòng / Mã",
    "recent.colMode": "Chế độ",
    "recent.colLangs": "Ngôn ngữ",
    "recent.colStatus": "Trạng thái",
    "recent.colDuration": "Thời lượng",
    "recent.colCost": "Chi phí",
    "recent.colActions": "Thao tác",
    "recent.rejoinBtn": "Vào lại phòng",
    "recent.historyAiBtn": "Lịch sử & AI",

    "page.syncAccountError":
      "Không thể đồng bộ thông tin ví Credit và gói dịch vụ. Quyền tạo phòng đang tạm giới hạn ở mức Free.",
    "page.topupQueuedNotice":
      "Đang chuyển sang cổng thanh toán Stripe cho gói {amount}...",
    "page.topupCheckoutError": "Không thể khởi tạo phiên thanh toán. Vui lòng thử lại.",
    "page.autoTopupNotice": "Auto Top-up đã chuyển sang trạng thái {status}.",
    "page.statusOn": "BẬT",
    "page.statusOff": "TẮT",
    "page.defaultRoomTitle": "Phiên dịch trực tiếp mới",
    "page.createRoomError": "Không thể kết nối máy chủ để tạo phòng dịch. Vui lòng thử lại sau.",
    "page.greeting": "Xin chào, {name}",
    "page.subtitle":
      "Quản lý số dư ví Credit 3 ngăn, khởi tạo phòng dịch trực tiếp và xem lại lịch sử biên bản AI.",
    "page.retryBtn": "Thử lại",
    "page.closeBtn": "Đóng",
  },
  en: {
    "skeleton.loading": "Loading workspace...",

    "wallet.availableBalance": "Available wallet balance",
    "wallet.planBadge": "{planName} Plan",
    "wallet.estBroadcast": "Est. ~{minutes} min Broadcast (100 listeners)",
    "wallet.estOneOnOne": "Est. ~{minutes} min 1-on-1 (2 participants)",
    "wallet.bucketsAria": "3-bucket Credit allocation",
    "wallet.promoTitle": "Promo: {amount}",
    "wallet.planTitle": "Plan: {amount}",
    "wallet.topupTitle": "Top-up: {amount}",
    "wallet.promoLabel": "Promo",
    "wallet.promoExpiry": "Exp {date}",
    "wallet.planLabel": "Plan",
    "wallet.planReset": "Reset {date}",
    "wallet.topupLabel": "Top-up",
    "wallet.noExpiry": "Never expires",
    "wallet.lowBalanceTitle": "Balance below {threshold}",
    "wallet.lowBalanceDesc": "Please top up to avoid interruption during live sessions.",
    "wallet.quickTopupBtn": "Quick Top-up (Stripe / VietQR)",
    "wallet.autoTopupDesc": "Auto top up {amount} when balance < {threshold}",
    "wallet.deductionPriority": "Deduction order: Promo → Plan → Top-up",
    "wallet.upgradePlanLink": "Upgrade & Billing →",
    "wallet.manageWalletLink": "Manage plan & wallet →",
    "wallet.modalTitle": "Top up Host wallet",
    "wallet.modalCloseAria": "Close top-up modal",
    "wallet.bonusHint": "{planName} plan receives +{bonusPct}% bonus Credits on top-ups",
    "wallet.tabStripe": "International Card (Stripe)",
    "wallet.tabVietqr": "VietQR Bank Transfer",
    "wallet.selectPackLabel": "Choose a Credit pack (never expires)",
    "wallet.stripeTitle": "Secure payment via Stripe Checkout",
    "wallet.stripeDescPrefix": "You pay",
    "wallet.stripeDescMiddle": "and receive",
    "wallet.stripeDescSuffix": "in your Top-up bucket right after confirmation.",
    "wallet.vietqrRatePrefix": "Converted:",
    "wallet.vietqrHint": "Scan with your banking app; Credits arrive automatically within 3–5 seconds.",
    "wallet.vietqrReadyDesc": "Click confirm to generate a dynamic VietQR code with a unique transfer reference.",
    "wallet.confirmTopupBtn": "Confirm top-up {amount}",

    "createRoom.langViLabel": "Vietnamese (vi-VN)",
    "createRoom.langViShort": "Vietnamese",
    "createRoom.errNoTarget": "Please select at least 1 target language.",
    "createRoom.errShortPasscode": "Room passcode must be at least 4 characters.",
    "createRoom.title": "Create a new translation room",
    "createRoom.subtitle": "Choose a mode, source language, and up to {max} target languages for listeners.",
    "createRoom.limitHint": "({plan} plan: max {minutes} min/room)",
    "createRoom.selectedCount": "Selected {count}/{max} target languages",
    "createRoom.roomTitleLabel": "Room title (optional)",
    "createRoom.roomTitlePlaceholder": "e.g. Q4 Partner Summit - Tokyo",
    "createRoom.sourceLangLabel": "Source language (Speaker)",
    "createRoom.roomModeLabel": "Room mode",
    "createRoom.broadcastTitle": "Broadcast (Hall / Webinar)",
    "createRoom.broadcastActiveDesc": "1 Host speaking · Up to {maxListeners} QR listeners · From 5 Cr/min (+2 Cr/extra lang)",
    "createRoom.broadcastLockedDesc": "1 Host speaking · 100 – 1,000 QR listeners · Unlocks on {plan}+",
    "createRoom.oneOnOneTitle": "1-on-1 (Two-way conversation)",
    "createRoom.oneOnOneDesc": "Two-way bilateral interpretation · 5 Cr/min",
    "createRoom.targetLangsLabel": "Target languages (select at least 1, max {max})",
    "createRoom.passcodeLabel": "Room passcode (optional)",
    "createRoom.passcodePlaceholderEnabled": "Leave empty for public room (min 4 characters)",
    "createRoom.passcodePlaceholderLocked": "Upgrade to PRO+ to set a room passcode",
    "createRoom.allowDownloadLabel": "Allow listeners to download transcripts (.TXT / .SRT)",
    "createRoom.submitBtn": "Create & open translation room",

    "recent.title": "Recent translation rooms",
    "recent.subtitle": "Track active sessions, duration, cost, and review AI summaries.",
    "recent.searchPlaceholder": "Search room title or code...",
    "recent.searchAria": "Search translation rooms",
    "recent.filterAria": "Filter room status",
    "recent.filterAll": "All statuses",
    "recent.filterLive": "LIVE",
    "recent.filterEnded": "Ended",
    "recent.emptyTitle": "No translation rooms yet",
    "recent.emptyDesc": "Select target languages and click \"Create & open translation room\" above.",
    "recent.colRoom": "Room / Code",
    "recent.colMode": "Mode",
    "recent.colLangs": "Languages",
    "recent.colStatus": "Status",
    "recent.colDuration": "Duration",
    "recent.colCost": "Cost",
    "recent.colActions": "Actions",
    "recent.rejoinBtn": "Rejoin room",
    "recent.historyAiBtn": "History & AI",

    "page.syncAccountError":
      "Unable to sync Credit wallet and subscription details. Room creation is temporarily limited to Free tier.",
    "page.topupQueuedNotice":
      "Redirecting to Stripe Checkout for {amount}...",
    "page.topupCheckoutError": "Unable to start payment checkout. Please try again.",
    "page.autoTopupNotice": "Auto Top-up switched to {status}.",
    "page.statusOn": "ON",
    "page.statusOff": "OFF",
    "page.defaultRoomTitle": "New live translation session",
    "page.createRoomError": "Unable to reach the server to create the room. Please try again later.",
    "page.greeting": "Hello, {name}",
    "page.subtitle":
      "Manage your 3-bucket Credit wallet, launch live translation rooms, and review AI transcript history.",
    "page.retryBtn": "Retry",
    "page.closeBtn": "Close",
  },
};
