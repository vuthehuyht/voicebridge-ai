import type { LocaleMessages } from "../types";

export type AdminMessageKey =
  | "shell.brandTitle"
  | "shell.roleBadge"
  | "shell.backToDashboard"
  | "shell.navLabel"
  | "shell.comingSoon"
  | "nav.overview"
  | "nav.hosts"
  | "nav.plansPricing"
  | "nav.payments"
  | "nav.promos"
  | "nav.operations"
  | "guard.checking"
  | "overview.title"
  | "overview.subtitle"
  | "overview.refresh"
  | "overview.refreshing"
  | "overview.loadingError"
  | "overview.windowLabel"
  | "period.day"
  | "period.week"
  | "period.month"
  | "period.custom"
  | "period.startLabel"
  | "period.endLabel"
  | "period.apply"
  | "period.invalidRange"
  | "margin.alertTitle"
  | "margin.alertDesc"
  | "margin.alertZeroRevenue"
  | "kpi.revenueTitle"
  | "kpi.revenueSub"
  | "kpi.cogsTitle"
  | "kpi.cogsSub"
  | "kpi.marginTitle"
  | "kpi.marginSub"
  | "kpi.marginNoRevenue"
  | "kpi.opsTitle"
  | "kpi.opsListeners"
  | "kpi.opsDauMau"
  | "kpi.opsActiveHosts"
  | "revenue.cardTitle"
  | "revenue.stripe"
  | "revenue.vietqr"
  | "revenue.subscription"
  | "revenue.topup"
  | "revenue.refund"
  | "cogs.cardTitle"
  | "cogs.stt"
  | "cogs.mt"
  | "cogs.tts"
  | "cogs.fanout"
  | "cogs.summary"
  | "credits.cardTitle"
  | "credits.granted"
  | "credits.consumed"
  | "credits.expired"
  | "credits.netDelta"
  | "confirmModal.reasonLabel"
  | "confirmModal.reasonPlaceholder"
  | "confirmModal.reasonErrorLength"
  | "confirmModal.confirm"
  | "confirmModal.submitting"
  | "confirmModal.cancel";

export const adminMessages: LocaleMessages<AdminMessageKey> = {
  vi: {
    "shell.brandTitle": "VoiceBridgeAI Admin",
    "shell.roleBadge": "ADMIN",
    "shell.backToDashboard": "Về trang Host",
    "shell.navLabel": "Điều hướng cổng quản trị",
    "shell.comingSoon": "Sắp có",
    "nav.overview": "Tổng quan điều hành",
    "nav.hosts": "Quản lý Host 360°",
    "nav.plansPricing": "Gói & bảng giá động",
    "nav.payments": "Đối soát & hoàn tiền",
    "nav.promos": "Mã khuyến mãi",
    "nav.operations": "Vận hành Live & Audit",
    "guard.checking": "Đang xác thực quyền quản trị viên...",
    "overview.title": "Tổng quan điều hành & vận hành",
    "overview.subtitle":
      "Theo dõi doanh thu thực thu, chi phí AI COGS, biên lợi nhuận gộp và tải phòng trực tiếp toàn sàn.",
    "overview.refresh": "Làm mới",
    "overview.refreshing": "Đang tải...",
    "overview.loadingError": "Không thể tải dữ liệu tổng quan quản trị.",
    "overview.windowLabel": "Kỳ báo cáo",
    "period.day": "24 giờ",
    "period.week": "7 ngày",
    "period.month": "30 ngày",
    "period.custom": "Tùy chỉnh",
    "period.startLabel": "Từ ngày",
    "period.endLabel": "Đến ngày",
    "period.apply": "Áp dụng",
    "period.invalidRange":
      "Vui lòng chọn đầy đủ ngày bắt đầu và ngày kết thúc hợp lệ (tối đa 366 ngày).",
    "margin.alertTitle": "Cảnh báo biên lợi nhuận gộp thấp (< {threshold}%)",
    "margin.alertDesc":
      "Biên lợi nhuận gộp hiện đạt {pct}% (lợi nhuận {profit}), thấp hơn ngưỡng an toàn {threshold}%.",
    "margin.alertZeroRevenue":
      "Hệ thống ghi nhận chi phí AI COGS ({cogs}) nhưng chưa có doanh thu trong kỳ.",
    "kpi.revenueTitle": "Doanh thu ròng",
    "kpi.revenueSub": "{count} giao dịch thành công",
    "kpi.cogsTitle": "Tổng chi phí AI COGS",
    "kpi.cogsSub": "STT, MT, TTS, Fan-out & Bedrock",
    "kpi.marginTitle": "Biên lợi nhuận gộp",
    "kpi.marginSub": "Lợi nhuận {profit} · Ngưỡng {threshold}%",
    "kpi.marginNoRevenue": "Chưa có doanh thu · Ngưỡng {threshold}%",
    "kpi.opsTitle": "Phòng đang hoạt động",
    "kpi.opsListeners": "{count} người nghe online",
    "kpi.opsDauMau": "DAU {dau} / MAU {mau}",
    "kpi.opsActiveHosts": "{count} Host đang hoạt động",
    "revenue.cardTitle": "Doanh thu theo cổng & loại giao dịch",
    "revenue.stripe": "Stripe",
    "revenue.vietqr": "VietQR",
    "revenue.subscription": "Gói Subscription",
    "revenue.topup": "Mua thêm Credit",
    "revenue.refund": "Hoàn tiền",
    "cogs.cardTitle": "Phân rã chi phí AI COGS",
    "cogs.stt": "Amazon Transcribe (STT)",
    "cogs.mt": "Amazon Translate (MT)",
    "cogs.tts": "Polly / Azure Neural TTS",
    "cogs.fanout": "Fan-out & truyền tải",
    "cogs.summary": "Bedrock AI Summary",
    "credits.cardTitle": "Kinh tế Credit trong kỳ",
    "credits.granted": "Credit đã cấp",
    "credits.consumed": "Credit đã tiêu thụ",
    "credits.expired": "Credit hết hạn (Breakage)",
    "credits.netDelta": "Biến động ròng",
    "confirmModal.reasonLabel": "Lý do thao tác (bắt buộc cho Audit Log)",
    "confirmModal.reasonPlaceholder": "Nhập lý do cụ thể (tối thiểu 3 ký tự)...",
    "confirmModal.reasonErrorLength": "Lý do thao tác phải từ 3 đến 1000 ký tự.",
    "confirmModal.confirm": "Xác nhận thực hiện",
    "confirmModal.submitting": "Đang xử lý...",
    "confirmModal.cancel": "Hủy",
  },
  en: {
    "shell.brandTitle": "VoiceBridgeAI Admin",
    "shell.roleBadge": "ADMIN",
    "shell.backToDashboard": "Host Dashboard",
    "shell.navLabel": "Admin portal navigation",
    "shell.comingSoon": "Soon",
    "nav.overview": "Executive Overview",
    "nav.hosts": "Hosts 360°",
    "nav.plansPricing": "Plans & Pricing",
    "nav.payments": "Payments & Refunds",
    "nav.promos": "Promo Codes",
    "nav.operations": "Live Ops & Audit",
    "guard.checking": "Verifying administrator privileges...",
    "overview.title": "Executive & Operations Overview",
    "overview.subtitle":
      "Monitor realized revenue, AI COGS, gross margin, and live platform concurrency.",
    "overview.refresh": "Refresh",
    "overview.refreshing": "Loading...",
    "overview.loadingError": "Unable to load admin overview metrics.",
    "overview.windowLabel": "Reporting window",
    "period.day": "24 hours",
    "period.week": "7 days",
    "period.month": "30 days",
    "period.custom": "Custom",
    "period.startLabel": "Start date",
    "period.endLabel": "End date",
    "period.apply": "Apply",
    "period.invalidRange":
      "Please select a valid start and end date (maximum 366 days).",
    "margin.alertTitle": "Low Gross Margin Alert (< {threshold}%)",
    "margin.alertDesc":
      "Gross margin is currently {pct}% (profit {profit}), below the {threshold}% safety threshold.",
    "margin.alertZeroRevenue":
      "AI COGS ({cogs}) were incurred with zero realized revenue in this window.",
    "kpi.revenueTitle": "Net Revenue",
    "kpi.revenueSub": "{count} succeeded transactions",
    "kpi.cogsTitle": "Total AI COGS",
    "kpi.cogsSub": "STT, MT, TTS, Fan-out & Bedrock",
    "kpi.marginTitle": "Gross Margin",
    "kpi.marginSub": "Profit {profit} · Threshold {threshold}%",
    "kpi.marginNoRevenue": "No revenue yet · Threshold {threshold}%",
    "kpi.opsTitle": "Active Live Rooms",
    "kpi.opsListeners": "{count} online listeners",
    "kpi.opsDauMau": "DAU {dau} / MAU {mau}",
    "kpi.opsActiveHosts": "{count} active hosts",
    "revenue.cardTitle": "Revenue by Provider & Type",
    "revenue.stripe": "Stripe",
    "revenue.vietqr": "VietQR",
    "revenue.subscription": "Subscriptions",
    "revenue.topup": "Credit Top-ups",
    "revenue.refund": "Refunds",
    "cogs.cardTitle": "AI COGS Breakdown",
    "cogs.stt": "Amazon Transcribe (STT)",
    "cogs.mt": "Amazon Translate (MT)",
    "cogs.tts": "Polly / Azure Neural TTS",
    "cogs.fanout": "Fan-out & Delivery",
    "cogs.summary": "Bedrock AI Summary",
    "credits.cardTitle": "Credit Economy",
    "credits.granted": "Credits Granted",
    "credits.consumed": "Credits Consumed",
    "credits.expired": "Credits Expired (Breakage)",
    "credits.netDelta": "Net Delta",
    "confirmModal.reasonLabel": "Audit reason (required)",
    "confirmModal.reasonPlaceholder": "Enter a clear reason (at least 3 characters)...",
    "confirmModal.reasonErrorLength": "Audit reason must be between 3 and 1000 characters.",
    "confirmModal.confirm": "Confirm Action",
    "confirmModal.submitting": "Processing...",
    "confirmModal.cancel": "Cancel",
  },
};
