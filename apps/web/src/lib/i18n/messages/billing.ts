import type { LocaleMessages } from "../types";

export type BillingMessageKey =
  | "planDisplay.modeBoth"
  | "planDisplay.modeOneOnOneOnly"
  | "planDisplay.summaryLine1"
  | "planDisplay.summaryLine2"
  | "planDisplay.summaryMaxMin"
  | "planDisplay.ttsSupported"
  | "planDisplay.ttsTextOnly"
  | "planDisplay.retentionLine"
  | "planDisplay.aiMultilingual"
  | "planDisplay.aiSourceOnly"
  | "planDisplay.autoTopupFeature"
  | "planDisplay.vatInvoiceFeature"
  | "planDisplay.brandingCustomLogo"
  | "planDisplay.exportOnlineOnly"
  | "planDisplay.aiCellMultilingual"
  | "planDisplay.aiCellSourceOnly"
  | "planDisplay.analyticsDetailedPdf"
  | "planDisplay.analyticsDetailedCsv"
  | "planDisplay.analyticsBasic"
  | "planDisplay.groupRooms"
  | "planDisplay.rowModes"
  | "planDisplay.rowTargetLangs"
  | "planDisplay.rowMaxListeners"
  | "planDisplay.rowConcurrentRooms"
  | "planDisplay.rowConcurrentMaxMin"
  | "planDisplay.rowPasscodeSchedule"
  | "planDisplay.rowMaxSpeakers"
  | "planDisplay.rowBranding"
  | "planDisplay.groupAi"
  | "planDisplay.rowTts"
  | "planDisplay.rowVoiceSelection"
  | "planDisplay.rowProfanity"
  | "planDisplay.groupTranscripts"
  | "planDisplay.rowRetention"
  | "planDisplay.retentionDays"
  | "planDisplay.rowExportFormats"
  | "planDisplay.rowListenerDownload"
  | "planDisplay.rowAiSummary"
  | "planDisplay.rowAnalytics"
  | "planDisplay.groupBilling"
  | "planDisplay.rowAutoDegrade"
  | "planDisplay.rowAutoTopup"
  | "planDisplay.rowVatInvoice"
  | "tabs.ariaLabel"
  | "tabs.plans"
  | "tabs.packs"
  | "tabs.topupHistory"
  | "tabs.usageHistory"
  | "autoDegrade.enabledStatus"
  | "autoDegrade.disabledStatus"
  | "autoDegrade.saveError"
  | "autoDegrade.title"
  | "autoDegrade.desc"
  | "autoDegrade.statusPrefix"
  | "autoDegrade.statusOn"
  | "autoDegrade.statusOff"
  | "autoDegrade.switchAria"
  | "autoTopup.title"
  | "autoTopup.unlockBadge"
  | "autoTopup.upsellDesc"
  | "autoTopup.cardSavedStatus"
  | "autoTopup.linkCardError"
  | "autoTopup.cardDeletedStatus"
  | "autoTopup.deleteCardError"
  | "autoTopup.thresholdError"
  | "autoTopup.enabledStatus"
  | "autoTopup.disabledStatus"
  | "autoTopup.saveError"
  | "autoTopup.savedCardsTitle"
  | "autoTopup.addCardBtn"
  | "autoTopup.loadingCards"
  | "autoTopup.noCards"
  | "autoTopup.defaultBadge"
  | "autoTopup.cardExpiry"
  | "autoTopup.deleteCardAria"
  | "autoTopup.configTitle"
  | "autoTopup.thresholdLabel"
  | "autoTopup.packLabel"
  | "autoTopup.statusPrefix"
  | "autoTopup.statusOn"
  | "autoTopup.statusOff"
  | "autoTopup.disableBtn"
  | "autoTopup.enableBtn"
  | "cancelModal.error"
  | "cancelModal.ariaLabel"
  | "cancelModal.title"
  | "cancelModal.descPrefix"
  | "cancelModal.descWithDatePrefix"
  | "cancelModal.descNoDate"
  | "cancelModal.descSuffix"
  | "cancelModal.keepBtn"
  | "cancelModal.confirmBtn"
  | "packGrid.checkoutCreated"
  | "packGrid.checkoutError"
  | "packGrid.title"
  | "packGrid.basePrefix"
  | "packGrid.buyBtn"
  | "planCard.ctaCurrent"
  | "planCard.ctaFree"
  | "planCard.ctaDowngrade"
  | "planCard.ctaUpgrade"
  | "planCard.currentBadge"
  | "planCard.perMonth"
  | "planCard.monthlyCreditsSuffix"
  | "planCard.freeTrialCredits"
  | "planCard.topupBonus"
  | "plansTab.lockedScheduled"
  | "plansTab.lockedUnavailable"
  | "plansTab.cancelSuccess"
  | "plansTab.downgradeSuccess"
  | "plansTab.downgradeError"
  | "plansTab.keepSuccess"
  | "plansTab.keepError"
  | "plansTab.checkoutSuccess"
  | "plansTab.checkoutError"
  | "plansTab.currentPlanLabel"
  | "plansTab.periodEndInfo"
  | "plansTab.freePlanInfo"
  | "plansTab.cancelScheduledPrefix"
  | "plansTab.afterDate"
  | "plansTab.endOfPeriod"
  | "plansTab.downgradeScheduledPrefix"
  | "plansTab.fromAfterDate"
  | "plansTab.nextRenewal"
  | "plansTab.keepCurrentBtn"
  | "plansTab.cancelRenewalBtn"
  | "plansTab.renewVietqrBtn"
  | "paymentMethod.label"
  | "paymentMethod.stripe"
  | "paymentMethod.vietqr"
  | "vietqrModal.ariaLabel"
  | "vietqrModal.title"
  | "vietqrModal.subtitle"
  | "vietqrModal.bankLabel"
  | "vietqrModal.accountLabel"
  | "vietqrModal.holderLabel"
  | "vietqrModal.amountLabel"
  | "vietqrModal.rateNote"
  | "vietqrModal.contentLabel"
  | "vietqrModal.copyBtn"
  | "vietqrModal.copiedBtn"
  | "vietqrModal.countdownLabel"
  | "vietqrModal.waitingStatus"
  | "vietqrModal.paidTitle"
  | "vietqrModal.paidDesc"
  | "vietqrModal.expiredTitle"
  | "vietqrModal.expiredDesc"
  | "vietqrModal.regenerateBtn"
  | "vietqrModal.closeBtn"
  | "vietqrModal.closeAria"
  | "promo.redeemSuccess"
  | "promo.redeemError"
  | "promo.title"
  | "promo.desc"
  | "promo.placeholder"
  | "promo.inputAria"
  | "promo.applyBtn"
  | "breakdown.csvError"
  | "breakdown.cellSessionTime"
  | "breakdown.sessionTimeNote"
  | "breakdown.cellMt"
  | "breakdown.cellTts"
  | "breakdown.cellListeners"
  | "breakdown.dialogAria"
  | "breakdown.title"
  | "breakdown.subtitlePrefix"
  | "breakdown.totalDeducted"
  | "breakdown.closeAria"
  | "breakdown.colDuration"
  | "breakdown.colListenerSec"
  | "breakdown.colChars"
  | "breakdown.colDeducted"
  | "breakdown.exportCsvBtn"
  | "stripeModal.notReadyError"
  | "stripeModal.verifyError"
  | "stripeModal.missingPmError"
  | "stripeModal.saveError"
  | "stripeModal.cardInputLabel"
  | "stripeModal.pciNote"
  | "stripeModal.cancelBtn"
  | "stripeModal.verifyingBtn"
  | "stripeModal.saveBtn"
  | "stripeModal.title"
  | "stripeModal.subtitle"
  | "stripeModal.closeAria"
  | "stripeModal.missingKeyPrefix"
  | "stripeModal.missingKeySuffix"
  | "stripeModal.closeBtn"
  | "topupHistory.loadError"
  | "topupHistory.receiptError"
  | "topupHistory.title"
  | "topupHistory.subtitle"
  | "topupHistory.filterAria"
  | "topupHistory.filterAll"
  | "topupHistory.loading"
  | "topupHistory.empty"
  | "topupHistory.colTime"
  | "topupHistory.colType"
  | "topupHistory.colProvider"
  | "topupHistory.colAmount"
  | "topupHistory.colCredits"
  | "topupHistory.colStatus"
  | "topupHistory.colReceipt"
  | "topupHistory.bonusLine"
  | "usageHistory.loadError"
  | "usageHistory.breakdownError"
  | "usageHistory.title"
  | "usageHistory.subtitle"
  | "usageHistory.filterAria"
  | "usageHistory.filterAll"
  | "usageHistory.eventRoomUsage"
  | "usageHistory.eventGrantPlan"
  | "usageHistory.eventGrantTopup"
  | "usageHistory.eventGrantPromo"
  | "usageHistory.eventExpired"
  | "usageHistory.loading"
  | "usageHistory.empty"
  | "usageHistory.colTime"
  | "usageHistory.colEvent"
  | "usageHistory.colDesc"
  | "usageHistory.colDelta"
  | "usageHistory.colBalanceAfter"
  | "usageHistory.colDetail"
  | "usageHistory.breakdownBtn"
  | "bucketsSummary.unavailable"
  | "bucketsSummary.title"
  | "bucketsSummary.subtitle"
  | "bucketsSummary.promoLabel"
  | "bucketsSummary.promoExpiry"
  | "bucketsSummary.noExpirySet"
  | "bucketsSummary.planLabel"
  | "bucketsSummary.planReset"
  | "bucketsSummary.paidCycle"
  | "bucketsSummary.topupLabel"
  | "bucketsSummary.topupNote"
  | "page.checkoutSuccess"
  | "page.checkoutCancel"
  | "page.loadError"
  | "page.loading"
  | "page.backToDashboard"
  | "page.title"
  | "page.subtitle"
  | "page.retryBtn"
  | "page.pastDueTitle"
  | "page.pastDuePrefix"
  | "page.pastDueWithDate"
  | "page.pastDueNoDate"
  | "page.pastDueSuffix"
  | "stripeDiscount.label"
  | "stripeDiscount.placeholder"
  | "stripeDiscount.applyBtn"
  | "stripeDiscount.applyError"
  | "stripeDiscount.clearBtn"
  | "stripeDiscount.appliedBadge"
  | "stripeDiscount.appliedHint"
  | "stripeDiscount.originalPrice"
  | "stripeDiscount.savings"
  | "stripeDiscount.notEligible";

export const billingMessages: LocaleMessages<BillingMessageKey> = {
  vi: {
    "planDisplay.modeBoth": "1-on-1 & Broadcast",
    "planDisplay.modeOneOnOneOnly": "Chỉ 1-on-1",
    "planDisplay.summaryLine1": "{modes} · {langs} ngôn ngữ · {listeners} người nghe",
    "planDisplay.summaryLine2": "{rooms} phòng song song{maxMinSuffix}",
    "planDisplay.summaryMaxMin": " (tối đa {minutes}p)",
    "planDisplay.ttsSupported": "Giọng đọc Neural TTS (Polly + Azure vi-VN)",
    "planDisplay.ttsTextOnly": "Phụ đề realtime (Text-only)",
    "planDisplay.retentionLine": "Lưu biên bản {days} ngày{formatsSuffix}",
    "planDisplay.aiMultilingual": "AI Summary đa ngôn ngữ (25 Cr)",
    "planDisplay.aiSourceOnly": "AI Summary ngôn ngữ gốc (15 Cr)",
    "planDisplay.autoTopupFeature": "Tự động nạp Credit (Auto Top-up)",
    "planDisplay.vatInvoiceFeature": "Xuất hóa đơn VAT PDF",
    "planDisplay.brandingCustomLogo": "Custom Logo/Màu",
    "planDisplay.exportOnlineOnly": "Chỉ xem online",
    "planDisplay.aiCellMultilingual": "Đa ngôn ngữ (25 Cr)",
    "planDisplay.aiCellSourceOnly": "Ngôn ngữ gốc (15 Cr)",
    "planDisplay.analyticsDetailedPdf": "Chi tiết + PDF",
    "planDisplay.analyticsDetailedCsv": "Chi tiết + CSV",
    "planDisplay.analyticsBasic": "Cơ bản",
    "planDisplay.groupRooms": "Phòng & điều khiển",
    "planDisplay.rowModes": "Chế độ phòng",
    "planDisplay.rowTargetLangs": "Ngôn ngữ đích đồng thời",
    "planDisplay.rowMaxListeners": "Sĩ số người nghe tối đa",
    "planDisplay.rowConcurrentRooms": "Số phòng chạy song song",
    "planDisplay.rowConcurrentMaxMin": "{rooms} (tối đa {minutes}p)",
    "planDisplay.rowPasscodeSchedule": "Mật khẩu phòng & lên lịch trước",
    "planDisplay.rowMaxSpeakers": "Nhiều diễn giả luân phiên (Co-Host)",
    "planDisplay.rowBranding": "Tùy biến thương hiệu phòng nghe",
    "planDisplay.groupAi": "AI & giọng đọc",
    "planDisplay.rowTts": "Giọng đọc Neural TTS (Polly + Azure vi-VN)",
    "planDisplay.rowVoiceSelection": "Chọn giọng đọc Nam / Nữ theo ngôn ngữ",
    "planDisplay.rowProfanity": "Lọc từ nhạy cảm (Profanity Masking)",
    "planDisplay.groupTranscripts": "Biên bản & hậu kỳ",
    "planDisplay.rowRetention": "Thời gian lưu trữ biên bản trên S3",
    "planDisplay.retentionDays": "{days} ngày",
    "planDisplay.rowExportFormats": "Định dạng xuất file biên bản",
    "planDisplay.rowListenerDownload": "Cho phép người nghe tải biên bản",
    "planDisplay.rowAiSummary": "AI tóm tắt cuộc họp (Bedrock)",
    "planDisplay.rowAnalytics": "Thống kê phân tích phiên (Analytics)",
    "planDisplay.groupBilling": "Thanh toán & hỗ trợ",
    "planDisplay.rowAutoDegrade": "Hạ cấp mềm tắt TTS khi còn < 1 phút",
    "planDisplay.rowAutoTopup": "Tự động nạp gói Credit (Auto Top-up)",
    "planDisplay.rowVatInvoice": "Xuất hóa đơn VAT doanh nghiệp (PDF)",

    "tabs.ariaLabel": "Mục thanh toán và ví Credit",
    "tabs.plans": "Gói dịch vụ",
    "tabs.packs": "Mua thêm Credit",
    "tabs.topupHistory": "Lịch sử nạp tiền",
    "tabs.usageHistory": "Lịch sử sử dụng",

    "autoDegrade.enabledStatus": "Đã bật tự động hạ cấp TTS sang Text-only khi ví còn dưới 1 phút.",
    "autoDegrade.disabledStatus": "Đã tắt tự động hạ cấp TTS.",
    "autoDegrade.saveError": "Không thể cập nhật cài đặt bảo vệ ví lúc này.",
    "autoDegrade.title": "Bảo vệ chi phí (Auto Degrade TTS)",
    "autoDegrade.desc":
      "Tự động hạ từ giọng nói TTS xuống chỉ phụ đề văn bản khi số dư ví còn dưới 1 phút để kéo dài thời lượng cuộc họp.",
    "autoDegrade.statusPrefix": "Trạng thái:",
    "autoDegrade.statusOn": "Đang bật",
    "autoDegrade.statusOff": "Đang tắt",
    "autoDegrade.switchAria": "Tự động hạ cấp TTS",

    "autoTopup.title": "Thẻ thanh toán đã lưu & Tự động nạp Credit (Auto Top-up)",
    "autoTopup.unlockBadge": "Mở khóa từ gói BUSINESS+",
    "autoTopup.upsellDesc":
      "Nâng cấp lên gói Business hoặc Enterprise để lưu thẻ Stripe (PCI-DSS) và tự động nạp Credit không gián đoạn khi sự kiện đang diễn ra.",
    "autoTopup.cardSavedStatus": "Đã lưu thẻ {brand} •••• {last4} làm phương thức mặc định.",
    "autoTopup.linkCardError": "Không thể liên kết thẻ Stripe lúc này.",
    "autoTopup.cardDeletedStatus": "Đã xóa thẻ thanh toán. Nếu là thẻ mặc định, Auto Top-up đã được tắt.",
    "autoTopup.deleteCardError": "Không thể xóa thẻ thanh toán.",
    "autoTopup.thresholdError": "Ngưỡng kích hoạt Auto Top-up phải từ 100 Cr trở lên.",
    "autoTopup.enabledStatus": "Đã bật Auto Top-up ({packCode}) khi ví dưới {threshold}.",
    "autoTopup.disabledStatus": "Đã tắt Auto Top-up.",
    "autoTopup.saveError": "Không thể cập nhật cấu hình Auto Top-up.",
    "autoTopup.savedCardsTitle": "Thẻ Stripe đã lưu",
    "autoTopup.addCardBtn": "+ Liên kết thẻ Stripe",
    "autoTopup.loadingCards": "Đang tải danh sách thẻ...",
    "autoTopup.noCards": "Chưa có thẻ nào được lưu. Liên kết thẻ để kích hoạt Auto Top-up.",
    "autoTopup.defaultBadge": "Mặc định",
    "autoTopup.cardExpiry": "Hết hạn {month}/{year}",
    "autoTopup.deleteCardAria": "Xóa thẻ {last4}",
    "autoTopup.configTitle": "Cấu hình Auto Top-up",
    "autoTopup.thresholdLabel": "Ngưỡng kích hoạt (Cr)",
    "autoTopup.packLabel": "Gói tự động nạp",
    "autoTopup.statusPrefix": "Trạng thái:",
    "autoTopup.statusOn": "Đang bật",
    "autoTopup.statusOff": "Đang tắt",
    "autoTopup.disableBtn": "Tắt Auto Top-up",
    "autoTopup.enableBtn": "Bật Auto Top-up",

    "cancelModal.error": "Không thể hủy gia hạn lúc này. Vui lòng thử lại.",
    "cancelModal.ariaLabel": "Xác nhận hủy gia hạn gói dịch vụ",
    "cancelModal.title": "Xác nhận hủy gia hạn cuối chu kỳ?",
    "cancelModal.descPrefix": "Gói",
    "cancelModal.descWithDatePrefix": "vẫn giữ nguyên quyền lợi đến hết ngày",
    "cancelModal.descNoDate": "vẫn giữ nguyên quyền lợi đến hết chu kỳ hiện tại",
    "cancelModal.descSuffix":
      ". Sau đó tài khoản sẽ chuyển về gói Free, Credit gói tháng chưa dùng sẽ reset về 0, và 100% Top-up Credits được bảo toàn.",
    "cancelModal.keepBtn": "Giữ lại gói",
    "cancelModal.confirmBtn": "Xác nhận hủy gia hạn",

    "packGrid.checkoutCreated": "Đã khởi tạo phiên thanh toán Stripe cho {packName} (+{credits}).",
    "packGrid.checkoutError": "Không thể tạo lệnh nạp Credit qua Stripe. Vui lòng thử lại.",
    "packGrid.title": "Gói nạp lẻ cố định qua Stripe (Ưu đãi gói {planCode}: +{bonusPct}% Bonus)",
    "packGrid.basePrefix": "Gốc:",
    "packGrid.buyBtn": "Mua {packName}",

    "planCard.ctaCurrent": "Gói hiện tại",
    "planCard.ctaFree": "Mặc định",
    "planCard.ctaDowngrade": "Hạ xuống {planName}",
    "planCard.ctaUpgrade": "Nâng lên {planName}",
    "planCard.currentBadge": "Đang dùng",
    "planCard.perMonth": "/tháng",
    "planCard.monthlyCreditsSuffix": "/ tháng",
    "planCard.freeTrialCredits": "200 Cr dùng thử (1 lần)",
    "planCard.topupBonus": "Bonus nạp lẻ: +{bonusPct}%",

    "plansTab.lockedScheduled": "Đã lên lịch",
    "plansTab.lockedUnavailable": "Chưa hỗ trợ hạ gói",
    "plansTab.cancelSuccess":
      "Đã ghi nhận hủy gia hạn cuối chu kỳ. Quyền lợi gói hiện tại vẫn được giữ nguyên đến hết ngày cuối chu kỳ và toàn bộ Top-up Credits được bảo toàn.",
    "plansTab.downgradeSuccess":
      "Đã lên lịch hạ xuống gói {planName}. Gói hiện tại giữ nguyên quyền lợi đến hết chu kỳ; gói {planName} được áp dụng từ kỳ gia hạn tiếp theo.",
    "plansTab.downgradeError": "Không thể lên lịch hạ gói. Vui lòng thử lại.",
    "plansTab.keepSuccess": "Đã hủy lịch hạ gói. Gói hiện tại sẽ tiếp tục được gia hạn như cũ.",
    "plansTab.keepError": "Không thể hủy lịch hạ gói. Vui lòng thử lại.",
    "plansTab.checkoutSuccess": "Đã khởi tạo phiên thanh toán Stripe cho gói {planName} (${price}/tháng).",
    "plansTab.checkoutError": "Không thể khởi tạo phiên thanh toán Stripe. Vui lòng thử lại.",
    "plansTab.currentPlanLabel": "Gói hiện tại",
    "plansTab.periodEndInfo": "Hết hạn chu kỳ hiện tại: {date} · Cổng thanh toán: {provider}",
    "plansTab.freePlanInfo":
      "Gói miễn phí không giới hạn thời gian. Nâng cấp bất cứ lúc nào để mở khóa Broadcast & TTS.",
    "plansTab.cancelScheduledPrefix": "Đã lên lịch hủy gia hạn — sẽ chuyển về gói",
    "plansTab.afterDate": "sau ngày {date}",
    "plansTab.endOfPeriod": "vào cuối chu kỳ hiện tại",
    "plansTab.downgradeScheduledPrefix": "Đã lên lịch hạ xuống gói",
    "plansTab.fromAfterDate": "từ sau ngày {date}",
    "plansTab.nextRenewal": "từ kỳ gia hạn tiếp theo",
    "plansTab.keepCurrentBtn": "Giữ gói hiện tại",
    "plansTab.cancelRenewalBtn": "Hủy gia hạn cuối chu kỳ",
    "plansTab.renewVietqrBtn": "Gia hạn bằng VietQR",
    "paymentMethod.label": "Phương thức thanh toán",
    "paymentMethod.stripe": "Thẻ quốc tế (Stripe)",
    "paymentMethod.vietqr": "Chuyển khoản VietQR",
    "vietqrModal.ariaLabel": "Thanh toán chuyển khoản VietQR",
    "vietqrModal.title": "Quét mã VietQR để thanh toán",
    "vietqrModal.subtitle": "Mở ứng dụng ngân hàng bất kỳ, quét mã QR hoặc chuyển khoản đúng số tiền và nội dung bên dưới.",
    "vietqrModal.bankLabel": "Ngân hàng",
    "vietqrModal.accountLabel": "Số tài khoản",
    "vietqrModal.holderLabel": "Chủ tài khoản",
    "vietqrModal.amountLabel": "Số tiền VND",
    "vietqrModal.rateNote": "Quy đổi từ ${usd} · Tỷ giá {rate} đ/USD",
    "vietqrModal.contentLabel": "Nội dung chuyển khoản (bắt buộc)",
    "vietqrModal.copyBtn": "Sao chép",
    "vietqrModal.copiedBtn": "Đã chép",
    "vietqrModal.countdownLabel": "Mã QR hết hạn sau: {time}",
    "vietqrModal.waitingStatus": "Đang chờ xác nhận chuyển khoản tự động...",
    "vietqrModal.paidTitle": "Thanh toán VietQR thành công!",
    "vietqrModal.paidDesc": "Hệ thống đã cộng {credits} vào tài khoản của bạn.",
    "vietqrModal.expiredTitle": "Mã VietQR đã hết hạn",
    "vietqrModal.expiredDesc": "Mã QR chỉ có hiệu lực trong 15 phút. Nếu bạn đã chuyển khoản đúng số tiền và nội dung, hệ thống vẫn tự động cộng credit trong vài phút, đừng chuyển lại. Nếu chưa chuyển, hãy tạo mã mới.",
    "vietqrModal.regenerateBtn": "Tạo mã QR mới",
    "vietqrModal.closeBtn": "Đóng",
    "vietqrModal.closeAria": "Đóng hộp thoại VietQR",

    "promo.redeemSuccess":
      "Áp dụng mã {code} thành công! Đã cộng {credits} vào ngăn Khuyến mãi.",
    "promo.redeemError": "Mã khuyến mãi không hợp lệ hoặc đã được sử dụng.",
    "promo.title": "Nhập mã khuyến mãi (Promo Code)",
    "promo.desc": "Credit từ mã khuyến mãi được cộng vào ngăn Khuyến mãi và ưu tiên trừ trước.",
    "promo.placeholder": "VD: LAUNCH500",
    "promo.inputAria": "Mã khuyến mãi",
    "promo.applyBtn": "Áp dụng",

    "breakdown.csvError": "Không thể tải file CSV đối soát phiên.",
    "breakdown.cellSessionTime": "Phí thời lượng phòng LIVE",
    "breakdown.sessionTimeNote": "Tính theo giây thực tế (đã gộp STT, dịch MT, giọng đọc TTS & người nghe).",
    "breakdown.cellMt": "MT Dịch",
    "breakdown.cellTts": "TTS Giọng nói",
    "breakdown.cellListeners": "Người nghe",
    "breakdown.dialogAria": "Bảng kê đối soát phiên dịch",
    "breakdown.title": "Đối soát phiên: {roomTitle}",
    "breakdown.subtitlePrefix": "Mã phòng:",
    "breakdown.totalDeducted": "Tổng trừ:",
    "breakdown.closeAria": "Đóng bảng kê",
    "breakdown.colDuration": "Thời lượng (s)",
    "breakdown.colListenerSec": "Người-giây",
    "breakdown.colChars": "Ký tự MT/TTS",
    "breakdown.colDeducted": "Trừ (Cr)",
    "breakdown.exportCsvBtn": "Xuất CSV",

    "stripeModal.notReadyError": "Khung nhập thẻ Stripe chưa sẵn sàng. Vui lòng thử lại.",
    "stripeModal.verifyError": "Không thể xác thực thẻ với Stripe. Vui lòng kiểm tra lại thông tin thẻ.",
    "stripeModal.missingPmError": "Stripe không trả về mã phương thức thanh toán hợp lệ.",
    "stripeModal.saveError": "Đã xảy ra lỗi khi lưu thẻ thanh toán.",
    "stripeModal.cardInputLabel": "Thông tin thẻ thanh toán (PCI-DSS qua Stripe)",
    "stripeModal.pciNote":
      "Số thẻ và CVV được mã hóa trực tiếp tới Stripe, không đi qua máy chủ VoiceBridge.",
    "stripeModal.cancelBtn": "Hủy",
    "stripeModal.verifyingBtn": "Đang xác thực thẻ...",
    "stripeModal.saveBtn": "Lưu thẻ mặc định",
    "stripeModal.title": "Liên kết thẻ thanh toán Stripe",
    "stripeModal.subtitle": "Dùng cho tính năng Auto Top-up khi số dư ví xuống dưới ngưỡng cài đặt.",
    "stripeModal.closeAria": "Đóng hộp thoại thêm thẻ",
    "stripeModal.missingKeyPrefix": "Chưa cấu hình khóa công khai Stripe (",
    "stripeModal.missingKeySuffix":
      "). Vui lòng thêm khóa Publishable Key của Stripe Sandbox/Live vào file môi trường frontend để nhập thẻ.",
    "stripeModal.closeBtn": "Đóng",

    "topupHistory.loadError": "Không thể tải lịch sử nạp tiền.",
    "topupHistory.receiptError": "Không thể tải biên lai PDF.",
    "topupHistory.title": "Lịch sử Nạp tiền & Mua gói",
    "topupHistory.subtitle":
      "Theo dõi các giao dịch Subscription, Top-up Pack, Auto Top-up, Promo và tải biên lai PDF.",
    "topupHistory.filterAria": "Lọc loại giao dịch",
    "topupHistory.filterAll": "Tất cả loại giao dịch",
    "topupHistory.loading": "Đang tải lịch sử nạp tiền...",
    "topupHistory.empty": "Chưa có giao dịch nạp tiền nào.",
    "topupHistory.colTime": "Thời gian",
    "topupHistory.colType": "Loại / Gói",
    "topupHistory.colProvider": "Cổng",
    "topupHistory.colAmount": "Số tiền",
    "topupHistory.colCredits": "Credits (+Bonus)",
    "topupHistory.colStatus": "Trạng thái",
    "topupHistory.colReceipt": "Biên lai",
    "topupHistory.bonusLine": "(gồm +{bonus} bonus)",

    "usageHistory.loadError": "Không thể tải lịch sử sử dụng Credit.",
    "usageHistory.breakdownError": "Không thể tải bảng kê đối soát phiên dịch.",
    "usageHistory.title": "Lịch sử Sử dụng Credit",
    "usageHistory.subtitle":
      "Sổ cái bất biến ghi nhận chi tiết từng đợt cấp, khấu trừ phiên dịch và hết hạn Credit.",
    "usageHistory.filterAria": "Lọc sự kiện sổ cái",
    "usageHistory.filterAll": "Tất cả sự kiện",
    "usageHistory.eventRoomUsage": "Phiên dịch (ROOM_USAGE)",
    "usageHistory.eventGrantPlan": "Cấp gói tháng",
    "usageHistory.eventGrantTopup": "Nạp thêm Credit",
    "usageHistory.eventGrantPromo": "Khuyến mãi",
    "usageHistory.eventExpired": "Hết hạn Credit",
    "usageHistory.loading": "Đang tải sổ cái Credit...",
    "usageHistory.empty": "Chưa có biến động Credit nào.",
    "usageHistory.colTime": "Thời gian",
    "usageHistory.colEvent": "Sự kiện",
    "usageHistory.colDesc": "Mô tả",
    "usageHistory.colDelta": "Biến động",
    "usageHistory.colBalanceAfter": "Số dư sau",
    "usageHistory.colDetail": "Chi tiết",
    "usageHistory.breakdownBtn": "Đối soát",

    "bucketsSummary.unavailable":
      "Không thể hiển thị số dư ví Credit 3 ngăn lúc này. Vui lòng bấm Thử lại ở phía trên.",
    "bucketsSummary.title": "Tổng số dư ví Credit 3 ngăn",
    "bucketsSummary.subtitle":
      "Thứ tự trừ nguyên tử: Khuyến mãi → Gói tháng → Nạp thêm (không hết hạn).",
    "bucketsSummary.promoLabel": "Ngăn 1 · Khuyến mãi",
    "bucketsSummary.promoExpiry": "Hết hạn: {date}",
    "bucketsSummary.noExpirySet": "Chưa có hạn dùng",
    "bucketsSummary.planLabel": "Ngăn 2 · Gói tháng",
    "bucketsSummary.planReset": "Làm mới vào: {date}",
    "bucketsSummary.paidCycle": "Theo chu kỳ gói trả phí",
    "bucketsSummary.topupLabel": "Ngăn 3 · Nạp thêm",
    "bucketsSummary.topupNote": "Bảo toàn 100%, không bao giờ hết hạn",

    "page.checkoutSuccess":
      "Thanh toán Stripe đã được ghi nhận. Số dư ví và quyền lợi gói của bạn đang được đồng bộ.",
    "page.checkoutCancel": "Bạn đã hủy phiên thanh toán Stripe. Không có khoản phí nào bị trừ.",
    "page.loadError": "Không thể tải đầy đủ thông tin gói dịch vụ và ví Credit. Vui lòng thử lại.",
    "page.loading": "Đang tải thông tin gói dịch vụ & ví Credit...",
    "page.backToDashboard": "Quay lại Dashboard",
    "page.title": "Gói dịch vụ & Ví Credit",
    "page.subtitle":
      "Quản lý gói Subscription, nạp thêm Credit qua Stripe, mã khuyến mãi và lịch sử đối soát.",
    "page.retryBtn": "Thử lại",
    "page.pastDueTitle": "Gia hạn thẻ thất bại — Đang trong 3 ngày ân hạn (Grace Period)",
    "page.pastDuePrefix": "Quyền lợi gói {planName} vẫn đang hoạt động. Vui lòng cập nhật phương thức thanh toán",
    "page.pastDueWithDate": "trong vòng 3 ngày kể từ {date}",
    "page.pastDueNoDate": "trong vòng 3 ngày kể từ khi gia hạn thất bại",
    "page.pastDueSuffix": "để tránh chuyển về gói Free.",

    "stripeDiscount.label": "Mã giảm giá Stripe (tùy chọn)",
    "stripeDiscount.placeholder": "Nhập mã giảm giá (vd: SAVE20)",
    "stripeDiscount.applyBtn": "Áp mã giảm",
    "stripeDiscount.applyError": "Không thể áp dụng mã giảm giá này.",
    "stripeDiscount.clearBtn": "Xóa mã",
    "stripeDiscount.appliedBadge": "Đã áp mã {code}",
    "stripeDiscount.appliedHint": "Giá sau giảm hiển thị trên từng gói bên dưới.",
    "stripeDiscount.originalPrice": "Giá gốc",
    "stripeDiscount.savings": "Tiết kiệm {amount}",
    "stripeDiscount.notEligible": "Mã không áp dụng cho gói này: {reason}",
  },
  en: {
    "planDisplay.modeBoth": "1-on-1 & Broadcast",
    "planDisplay.modeOneOnOneOnly": "1-on-1 only",
    "planDisplay.summaryLine1": "{modes} · {langs} languages · {listeners} listeners",
    "planDisplay.summaryLine2": "{rooms} concurrent rooms{maxMinSuffix}",
    "planDisplay.summaryMaxMin": " (max {minutes}m)",
    "planDisplay.ttsSupported": "Neural TTS Voice (Polly + Azure vi-VN)",
    "planDisplay.ttsTextOnly": "Realtime Subtitles (Text-only)",
    "planDisplay.retentionLine": "{days}-day transcript retention{formatsSuffix}",
    "planDisplay.aiMultilingual": "Multilingual AI Summary (25 Cr)",
    "planDisplay.aiSourceOnly": "Source-language AI Summary (15 Cr)",
    "planDisplay.autoTopupFeature": "Auto Top-up Credits",
    "planDisplay.vatInvoiceFeature": "VAT PDF Invoice Export",
    "planDisplay.brandingCustomLogo": "Custom Logo/Color",
    "planDisplay.exportOnlineOnly": "Online view only",
    "planDisplay.aiCellMultilingual": "Multilingual (25 Cr)",
    "planDisplay.aiCellSourceOnly": "Source only (15 Cr)",
    "planDisplay.analyticsDetailedPdf": "Detailed + PDF",
    "planDisplay.analyticsDetailedCsv": "Detailed + CSV",
    "planDisplay.analyticsBasic": "Basic",
    "planDisplay.groupRooms": "Rooms & Controls",
    "planDisplay.rowModes": "Room modes",
    "planDisplay.rowTargetLangs": "Concurrent target languages",
    "planDisplay.rowMaxListeners": "Max listeners per room",
    "planDisplay.rowConcurrentRooms": "Concurrent active rooms",
    "planDisplay.rowConcurrentMaxMin": "{rooms} (max {minutes}m)",
    "planDisplay.rowPasscodeSchedule": "Room passcode & scheduling",
    "planDisplay.rowMaxSpeakers": "Multiple rotating speakers (Co-Host)",
    "planDisplay.rowBranding": "Listener room branding",
    "planDisplay.groupAi": "AI & Voice",
    "planDisplay.rowTts": "Neural TTS Voice (Polly + Azure vi-VN)",
    "planDisplay.rowVoiceSelection": "Male / Female voice selection per language",
    "planDisplay.rowProfanity": "Profanity Masking",
    "planDisplay.groupTranscripts": "Transcripts & Post-Session",
    "planDisplay.rowRetention": "S3 transcript retention",
    "planDisplay.retentionDays": "{days} days",
    "planDisplay.rowExportFormats": "Transcript export formats",
    "planDisplay.rowListenerDownload": "Allow listener transcript download",
    "planDisplay.rowAiSummary": "AI Meeting Summary (Bedrock)",
    "planDisplay.rowAnalytics": "Session Analytics",
    "planDisplay.groupBilling": "Billing & Support",
    "planDisplay.rowAutoDegrade": "Graceful TTS-to-text degradation (< 1 min)",
    "planDisplay.rowAutoTopup": "Auto Top-up Credit packs",
    "planDisplay.rowVatInvoice": "Company VAT Invoice (PDF)",

    "tabs.ariaLabel": "Billing and Credit wallet sections",
    "tabs.plans": "Plans",
    "tabs.packs": "Buy Credits",
    "tabs.topupHistory": "Top-up History",
    "tabs.usageHistory": "Usage History",

    "autoDegrade.enabledStatus": "Enabled auto-degrade from TTS to Text-only below 1 minute.",
    "autoDegrade.disabledStatus": "Disabled auto-degrade TTS.",
    "autoDegrade.saveError": "Unable to update wallet protection setting right now.",
    "autoDegrade.title": "Cost Protection (Auto Degrade TTS)",
    "autoDegrade.desc":
      "Automatically switch from TTS voice to text subtitles when balance drops below 1 minute to extend your session.",
    "autoDegrade.statusPrefix": "Status:",
    "autoDegrade.statusOn": "Enabled",
    "autoDegrade.statusOff": "Disabled",
    "autoDegrade.switchAria": "Auto Degrade TTS",

    "autoTopup.title": "Saved Payment Cards & Auto Top-up",
    "autoTopup.unlockBadge": "Unlocks on BUSINESS+",
    "autoTopup.upsellDesc":
      "Upgrade to Business or Enterprise to save Stripe cards (PCI-DSS) and enable uninterrupted Auto Top-up during live events.",
    "autoTopup.cardSavedStatus": "Saved {brand} •••• {last4} as your default payment method.",
    "autoTopup.linkCardError": "Unable to link Stripe card right now.",
    "autoTopup.cardDeletedStatus": "Card removed. If it was the default card, Auto Top-up has been disabled.",
    "autoTopup.deleteCardError": "Unable to remove payment card.",
    "autoTopup.thresholdError": "Auto Top-up trigger threshold must be at least 100 Cr.",
    "autoTopup.enabledStatus": "Enabled Auto Top-up ({packCode}) when balance falls below {threshold}.",
    "autoTopup.disabledStatus": "Disabled Auto Top-up.",
    "autoTopup.saveError": "Unable to update Auto Top-up settings.",
    "autoTopup.savedCardsTitle": "Saved Stripe cards",
    "autoTopup.addCardBtn": "+ Link Stripe card",
    "autoTopup.loadingCards": "Loading saved cards...",
    "autoTopup.noCards": "No cards saved yet. Link a card to enable Auto Top-up.",
    "autoTopup.defaultBadge": "Default",
    "autoTopup.cardExpiry": "Expires {month}/{year}",
    "autoTopup.deleteCardAria": "Remove card {last4}",
    "autoTopup.configTitle": "Auto Top-up settings",
    "autoTopup.thresholdLabel": "Trigger threshold (Cr)",
    "autoTopup.packLabel": "Auto top-up pack",
    "autoTopup.statusPrefix": "Status:",
    "autoTopup.statusOn": "Enabled",
    "autoTopup.statusOff": "Disabled",
    "autoTopup.disableBtn": "Disable Auto Top-up",
    "autoTopup.enableBtn": "Enable Auto Top-up",

    "cancelModal.error": "Unable to cancel renewal right now. Please try again.",
    "cancelModal.ariaLabel": "Confirm subscription renewal cancellation",
    "cancelModal.title": "Cancel renewal at period end?",
    "cancelModal.descPrefix": "Your",
    "cancelModal.descWithDatePrefix": "plan benefits remain active until",
    "cancelModal.descNoDate": "plan benefits remain active until the end of the current period",
    "cancelModal.descSuffix":
      ". Afterwards, your account switches to Free, unused monthly Plan Credits reset to 0, and 100% of Top-up Credits are preserved.",
    "cancelModal.keepBtn": "Keep plan",
    "cancelModal.confirmBtn": "Confirm cancellation",

    "packGrid.checkoutCreated": "Stripe Checkout started for {packName} (+{credits}).",
    "packGrid.checkoutError": "Unable to start Stripe Credit top-up. Please try again.",
    "packGrid.title": "Fixed Stripe Credit Packs ({planCode} perk: +{bonusPct}% Bonus)",
    "packGrid.basePrefix": "Base:",
    "packGrid.buyBtn": "Buy {packName}",

    "planCard.ctaCurrent": "Current plan",
    "planCard.ctaFree": "Default",
    "planCard.ctaDowngrade": "Downgrade to {planName}",
    "planCard.ctaUpgrade": "Upgrade to {planName}",
    "planCard.currentBadge": "Active",
    "planCard.perMonth": "/month",
    "planCard.monthlyCreditsSuffix": "/ month",
    "planCard.freeTrialCredits": "200 Cr trial (one-time)",
    "planCard.topupBonus": "Top-up bonus: +{bonusPct}%",

    "plansTab.lockedScheduled": "Scheduled",
    "plansTab.lockedUnavailable": "Downgrade unavailable",
    "plansTab.cancelSuccess":
      "End-of-period cancellation recorded. Current plan benefits remain active until the end of the cycle and all Top-up Credits are preserved.",
    "plansTab.downgradeSuccess":
      "Scheduled downgrade to {planName}. Current benefits remain active until the cycle ends; {planName} applies on your next renewal.",
    "plansTab.downgradeError": "Unable to schedule downgrade. Please try again.",
    "plansTab.keepSuccess": "Scheduled downgrade cancelled. Your current plan will renew as usual.",
    "plansTab.keepError": "Unable to cancel scheduled downgrade. Please try again.",
    "plansTab.checkoutSuccess": "Stripe Checkout started for {planName} (${price}/month).",
    "plansTab.checkoutError": "Unable to start Stripe Checkout. Please try again.",
    "plansTab.currentPlanLabel": "Current plan",
    "plansTab.periodEndInfo": "Current cycle ends: {date} · Provider: {provider}",
    "plansTab.freePlanInfo":
      "Free plan never expires. Upgrade anytime to unlock Broadcast & Neural TTS.",
    "plansTab.cancelScheduledPrefix": "Cancellation scheduled — will switch to",
    "plansTab.afterDate": "after {date}",
    "plansTab.endOfPeriod": "at the end of the current cycle",
    "plansTab.downgradeScheduledPrefix": "Scheduled downgrade to",
    "plansTab.fromAfterDate": "starting after {date}",
    "plansTab.nextRenewal": "on next renewal",
    "plansTab.keepCurrentBtn": "Keep current plan",
    "plansTab.cancelRenewalBtn": "Cancel at period end",
    "plansTab.renewVietqrBtn": "Renew with VietQR",
    "paymentMethod.label": "Payment method",
    "paymentMethod.stripe": "International Card (Stripe)",
    "paymentMethod.vietqr": "VietQR Bank Transfer",
    "vietqrModal.ariaLabel": "VietQR bank transfer payment",
    "vietqrModal.title": "Scan VietQR to Pay",
    "vietqrModal.subtitle": "Open any Vietnamese banking app, scan the QR code or transfer the exact amount and reference below.",
    "vietqrModal.bankLabel": "Bank",
    "vietqrModal.accountLabel": "Account Number",
    "vietqrModal.holderLabel": "Account Holder",
    "vietqrModal.amountLabel": "Amount (VND)",
    "vietqrModal.rateNote": "Converted from ${usd} · Rate {rate} VND/USD",
    "vietqrModal.contentLabel": "Transfer Reference (required)",
    "vietqrModal.copyBtn": "Copy",
    "vietqrModal.copiedBtn": "Copied",
    "vietqrModal.countdownLabel": "QR expires in: {time}",
    "vietqrModal.waitingStatus": "Waiting for automatic bank confirmation...",
    "vietqrModal.paidTitle": "VietQR Payment Confirmed!",
    "vietqrModal.paidDesc": "Credited {credits} to your account.",
    "vietqrModal.expiredTitle": "VietQR Code Expired",
    "vietqrModal.expiredDesc": "This QR code was valid for 15 minutes. If you already transferred the exact amount with this reference, your credits will still be added automatically within a few minutes, so do not pay again. Otherwise, generate a new code.",
    "vietqrModal.regenerateBtn": "Generate New QR",
    "vietqrModal.closeBtn": "Close",
    "vietqrModal.closeAria": "Close VietQR dialog",

    "promo.redeemSuccess":
      "Promo code {code} applied! Added {credits} to your Promo bucket.",
    "promo.redeemError": "Invalid or already redeemed promo code.",
    "promo.title": "Redeem Promo Code",
    "promo.desc": "Promo Credits are added to your Promo bucket and deducted first.",
    "promo.placeholder": "e.g. LAUNCH500",
    "promo.inputAria": "Promo code",
    "promo.applyBtn": "Apply",

    "breakdown.csvError": "Unable to download session breakdown CSV.",
    "breakdown.cellSessionTime": "LIVE room session fee",
    "breakdown.sessionTimeNote": "Billed per LIVE second (includes STT, MT translation, TTS audio & listeners).",
    "breakdown.cellMt": "MT Translation",
    "breakdown.cellTts": "TTS Voice",
    "breakdown.cellListeners": "Listeners",
    "breakdown.dialogAria": "Session billing breakdown",
    "breakdown.title": "Session breakdown: {roomTitle}",
    "breakdown.subtitlePrefix": "Room ID:",
    "breakdown.totalDeducted": "Total deducted:",
    "breakdown.closeAria": "Close breakdown",
    "breakdown.colDuration": "Duration (s)",
    "breakdown.colListenerSec": "Listener-sec",
    "breakdown.colChars": "MT/TTS Chars",
    "breakdown.colDeducted": "Deducted (Cr)",
    "breakdown.exportCsvBtn": "Export CSV",

    "stripeModal.notReadyError": "Stripe card input is not ready. Please try again.",
    "stripeModal.verifyError": "Unable to verify card with Stripe. Please check your card details.",
    "stripeModal.missingPmError": "Stripe did not return a valid payment method ID.",
    "stripeModal.saveError": "An error occurred while saving your payment card.",
    "stripeModal.cardInputLabel": "Payment card details (PCI-DSS via Stripe)",
    "stripeModal.pciNote":
      "Card number and CVV are encrypted directly to Stripe and never pass through VoiceBridge servers.",
    "stripeModal.cancelBtn": "Cancel",
    "stripeModal.verifyingBtn": "Verifying card...",
    "stripeModal.saveBtn": "Save default card",
    "stripeModal.title": "Link Stripe Payment Card",
    "stripeModal.subtitle": "Used for Auto Top-up when your wallet balance drops below your threshold.",
    "stripeModal.closeAria": "Close add card dialog",
    "stripeModal.missingKeyPrefix": "Stripe publishable key is not configured (",
    "stripeModal.missingKeySuffix":
      "). Please set your Stripe Sandbox/Live Publishable Key in the frontend environment file.",
    "stripeModal.closeBtn": "Close",

    "topupHistory.loadError": "Unable to load top-up history.",
    "topupHistory.receiptError": "Unable to download PDF receipt.",
    "topupHistory.title": "Top-up & Subscription History",
    "topupHistory.subtitle":
      "Track Subscription, Top-up Pack, Auto Top-up, and Promo transactions and download PDF receipts.",
    "topupHistory.filterAria": "Filter transaction type",
    "topupHistory.filterAll": "All transaction types",
    "topupHistory.loading": "Loading top-up history...",
    "topupHistory.empty": "No top-up transactions yet.",
    "topupHistory.colTime": "Time",
    "topupHistory.colType": "Type / Plan",
    "topupHistory.colProvider": "Provider",
    "topupHistory.colAmount": "Amount",
    "topupHistory.colCredits": "Credits (+Bonus)",
    "topupHistory.colStatus": "Status",
    "topupHistory.colReceipt": "Receipt",
    "topupHistory.bonusLine": "(incl. +{bonus} bonus)",

    "usageHistory.loadError": "Unable to load Credit usage history.",
    "usageHistory.breakdownError": "Unable to load session billing breakdown.",
    "usageHistory.title": "Credit Usage History",
    "usageHistory.subtitle":
      "Immutable ledger recording every grant, live session deduction, and Credit expiration.",
    "usageHistory.filterAria": "Filter ledger events",
    "usageHistory.filterAll": "All events",
    "usageHistory.eventRoomUsage": "Live Session (ROOM_USAGE)",
    "usageHistory.eventGrantPlan": "Monthly Plan Grant",
    "usageHistory.eventGrantTopup": "Top-up Credit",
    "usageHistory.eventGrantPromo": "Promo Grant",
    "usageHistory.eventExpired": "Credit Expired",
    "usageHistory.loading": "Loading Credit ledger...",
    "usageHistory.empty": "No Credit ledger activity yet.",
    "usageHistory.colTime": "Time",
    "usageHistory.colEvent": "Event",
    "usageHistory.colDesc": "Description",
    "usageHistory.colDelta": "Delta",
    "usageHistory.colBalanceAfter": "Balance After",
    "usageHistory.colDetail": "Details",
    "usageHistory.breakdownBtn": "Breakdown",

    "bucketsSummary.unavailable":
      "Unable to display 3-bucket Credit balance right now. Please click Retry above.",
    "bucketsSummary.title": "Total 3-Bucket Credit Balance",
    "bucketsSummary.subtitle":
      "Atomic deduction order: Promo → Plan → Top-up (never expires).",
    "bucketsSummary.promoLabel": "Bucket 1 · Promo",
    "bucketsSummary.promoExpiry": "Expires: {date}",
    "bucketsSummary.noExpirySet": "No expiration set",
    "bucketsSummary.planLabel": "Bucket 2 · Monthly Plan",
    "bucketsSummary.planReset": "Resets on: {date}",
    "bucketsSummary.paidCycle": "Per paid billing cycle",
    "bucketsSummary.topupLabel": "Bucket 3 · Top-up",
    "bucketsSummary.topupNote": "100% preserved, never expires",

    "page.checkoutSuccess":
      "Stripe payment recorded. Your wallet balance and plan entitlements are syncing.",
    "page.checkoutCancel": "Stripe checkout was cancelled. No charges were made.",
    "page.loadError": "Unable to load all plan and Credit wallet details. Please try again.",
    "page.loading": "Loading plans & Credit wallet...",
    "page.backToDashboard": "Back to Dashboard",
    "page.title": "Plans & Credit Wallet",
    "page.subtitle":
      "Manage your Subscription, top up Credits via Stripe, redeem promo codes, and inspect billing history.",
    "page.retryBtn": "Retry",
    "page.pastDueTitle": "Card renewal failed — In 3-day Grace Period",
    "page.pastDuePrefix": "Your {planName} benefits remain active. Please update your payment method",
    "page.pastDueWithDate": "within 3 days of {date}",
    "page.pastDueNoDate": "within 3 days of the failed renewal",
    "page.pastDueSuffix": "to avoid downgrading to Free.",

    "stripeDiscount.label": "Stripe Discount Code (optional)",
    "stripeDiscount.placeholder": "Enter promo code (e.g. SAVE20)",
    "stripeDiscount.applyBtn": "Apply Discount",
    "stripeDiscount.applyError": "Unable to apply this promo code.",
    "stripeDiscount.clearBtn": "Clear",
    "stripeDiscount.appliedBadge": "Applied {code}",
    "stripeDiscount.appliedHint": "Discounted prices are shown on each card below.",
    "stripeDiscount.originalPrice": "Original price",
    "stripeDiscount.savings": "Save {amount}",
    "stripeDiscount.notEligible": "Code does not apply to this item: {reason}",
  },
};
