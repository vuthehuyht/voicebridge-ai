import type { LocaleMessages } from "../types";

export type AdminMessageKey =
  | "shell.brandTitle"
  | "shell.roleBadge"
  | "shell.backToDashboard"
  | "shell.signOut"
  | "shell.signOutError"
  | "shell.navLabel"
  | "shell.comingSoon"
  | "login.title"
  | "login.subtitle"
  | "login.emailLabel"
  | "login.passwordLabel"
  | "login.rememberMe"
  | "login.submit"
  | "login.submitting"
  | "login.backToHostLogin"
  | "login.accessDenied"
  | "login.requiredFields"
  | "login.networkError"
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
  | "confirmModal.cancel"
  | "hosts.title"
  | "hosts.subtitle"
  | "hosts.tabs.directory"
  | "hosts.tabs.antiAbuse"
  | "hosts.filters.searchPlaceholder"
  | "hosts.filters.allPlans"
  | "hosts.filters.allStatuses"
  | "hosts.filters.searchButton"
  | "hosts.table.host"
  | "hosts.table.plan"
  | "hosts.table.status"
  | "hosts.table.credits"
  | "hosts.table.createdAt"
  | "hosts.table.actions"
  | "hosts.table.inspect"
  | "hosts.table.empty"
  | "hosts.pagination"
  | "hosts.prevPage"
  | "hosts.nextPage"
  | "hosts.loadError"
  | "hostDetail.backToList"
  | "hostDetail.loadError"
  | "hostDetail.suspendAction"
  | "hostDetail.activateAction"
  | "hostDetail.suspendTitle"
  | "hostDetail.activateTitle"
  | "hostDetail.statusUpdated"
  | "hostDetail.profileTitle"
  | "hostDetail.fullName"
  | "hostDetail.phone"
  | "hostDetail.timezone"
  | "hostDetail.company"
  | "hostDetail.taxCode"
  | "hostDetail.address"
  | "hostDetail.subscriptionTitle"
  | "hostDetail.assignPlanAction"
  | "hostDetail.planName"
  | "hostDetail.provider"
  | "hostDetail.periodEnd"
  | "hostDetail.noSubscription"
  | "hostDetail.walletTitle"
  | "hostDetail.adjustWalletAction"
  | "hostDetail.promoBucket"
  | "hostDetail.planBucket"
  | "hostDetail.topupBucket"
  | "hostDetail.totalCredits"
  | "hostDetail.transactionsTitle"
  | "hostDetail.noTransactions"
  | "hostDetail.roomsTitle"
  | "hostDetail.noRooms"
  | "hostDetail.retryExport"
  | "hostDetail.retryExportTitle"
  | "hostDetail.retryExportSuccess"
  | "hostDetail.revokeShareLink"
  | "hostDetail.revokeShareLinkTitle"
  | "hostDetail.revokeShareLinkSuccess"
  | "hostDetail.revokedBadge"
  | "hostDetail.subModal.title"
  | "hostDetail.subModal.planLabel"
  | "hostDetail.subModal.durationLabel"
  | "hostDetail.subModal.grantCreditsLabel"
  | "hostDetail.subModal.reasonLabel"
  | "hostDetail.subModal.submit"
  | "hostDetail.subModal.invalidDuration"
  | "hostDetail.subModal.success"
  | "hostDetail.walletModal.title"
  | "hostDetail.walletModal.bucketLabel"
  | "hostDetail.walletModal.deltaLabel"
  | "hostDetail.walletModal.expiresLabel"
  | "hostDetail.walletModal.reasonLabel"
  | "hostDetail.walletModal.submit"
  | "hostDetail.walletModal.invalidDelta"
  | "hostDetail.walletModal.invalidExpires"
  | "hostDetail.walletModal.success"
  | "antiAbuse.domainsTitle"
  | "antiAbuse.domainsSubtitle"
  | "antiAbuse.domainPlaceholder"
  | "antiAbuse.addDomainButton"
  | "antiAbuse.addDomainModalTitle"
  | "antiAbuse.removeDomainModalTitle"
  | "antiAbuse.customDomains"
  | "antiAbuse.builtinDomains"
  | "antiAbuse.noCustomDomains"
  | "antiAbuse.rateLimitsTitle"
  | "antiAbuse.noRateLimits"
  | "antiAbuse.unblockIp"
  | "antiAbuse.unblockIpModalTitle"
  | "antiAbuse.cooldownsTitle"
  | "antiAbuse.cooldownEmailPlaceholder"
  | "antiAbuse.searchCooldown"
  | "antiAbuse.noCooldowns"
  | "antiAbuse.clearCooldown"
  | "antiAbuse.clearCooldownModalTitle"
  | "antiAbuse.loadError"
  | "antiAbuse.actionSuccess"
  | "plansPricing.title"
  | "plansPricing.subtitle"
  | "plansPricing.loadError"
  | "plansPricing.saveSuccess"
  | "plansPricing.tabs.plans"
  | "plansPricing.tabs.packs"
  | "plansPricing.tabs.pricing"
  | "plansPricing.editAction"
  | "plansPricing.active"
  | "plansPricing.inactive"
  | "plansPricing.planModal.title"
  | "plansPricing.planModal.nameLabel"
  | "plansPricing.planModal.priceLabel"
  | "plansPricing.planModal.monthlyCreditsLabel"
  | "plansPricing.planModal.bonusLabel"
  | "plansPricing.planModal.isActiveLabel"
  | "plansPricing.planModal.entitlementsLabel"
  | "plansPricing.planModal.invalidJson"
  | "plansPricing.planModal.invalidNumber"
  | "plansPricing.planModal.submit"
  | "plansPricing.packModal.title"
  | "plansPricing.packModal.nameLabel"
  | "plansPricing.packModal.priceLabel"
  | "plansPricing.packModal.creditsLabel"
  | "plansPricing.packModal.isActiveLabel"
  | "plansPricing.packModal.invalidNumber"
  | "plansPricing.packModal.submit"
  | "plansPricing.pricingForm.title"
  | "plansPricing.pricingForm.vndRateLabel"
  | "plansPricing.pricingForm.invalidNumbers"
  | "plansPricing.pricingForm.publishButton"
  | "plansPricing.pricingForm.historyTitle"
  | "plansPricing.table.code"
  | "plansPricing.table.name"
  | "plansPricing.table.priceUsd"
  | "plansPricing.table.monthlyCredits"
  | "plansPricing.table.bonusPct"
  | "plansPricing.table.baseCredits"
  | "plansPricing.table.status"
  | "plansPricing.history.version"
  | "plansPricing.history.rates"
  | "plansPricing.history.fxRate"
  | "plansPricing.history.reason"
  | "plansPricing.pricingForm.baseCreditsLabel"
  | "plansPricing.pricingForm.extraLangCreditsLabel"
  | "plansPricing.pricingForm.sttCreditsLabel"
  | "plansPricing.pricingForm.mtCreditsLabel"
  | "plansPricing.pricingForm.ttsCreditsLabel"
  | "plansPricing.pricingForm.listenerCreditsLabel"
  | "plansPricing.pricingForm.aiSummaryProLabel"
  | "plansPricing.pricingForm.aiSummaryBusinessLabel"
  | "plansPricing.pricingForm.sttCogsLabel"
  | "plansPricing.pricingForm.mtCogsLabel"
  | "plansPricing.pricingForm.ttsCogsLabel"
  | "plansPricing.pricingForm.fanoutCogsLabel"
  | "payments.title"
  | "payments.subtitle"
  | "payments.loadError"
  | "payments.exportCsv"
  | "payments.exportError"
  | "payments.filters.searchPlaceholder"
  | "payments.filters.allProviders"
  | "payments.filters.allStatuses"
  | "payments.filters.providerAria"
  | "payments.filters.statusAria"
  | "payments.filters.searchButton"
  | "payments.table.transaction"
  | "payments.table.host"
  | "payments.table.providerType"
  | "payments.table.amount"
  | "payments.table.credits"
  | "payments.table.status"
  | "payments.table.reference"
  | "payments.reviewFlag.LATE_TRANSFER"
  | "payments.reviewFlag.AMOUNT_MISMATCH"
  | "payments.reviewFlag.OVERPAID"
  | "payments.reviewFlag.DUPLICATE_TRANSFER"
  | "payments.reviewFlag.HOST_DELETED"
  | "payments.reviewFlag.STRIPE_CANCEL_PENDING"
  | "payments.reviewFlag.PROMO_REUSED"
  | "payments.table.actions"
  | "payments.table.empty"
  | "payments.actions.reconcile"
  | "payments.actions.refund"
  | "payments.reconcileSuccess"
  | "payments.reconcileError"
  | "payments.refundSuccess"
  | "payments.refundError"
  | "payments.reconcileModal.title"
  | "payments.reconcileModal.bankRefLabel"
  | "payments.reconcileModal.bankRefPlaceholder"
  | "payments.reconcileModal.invalidBankRef"
  | "payments.reconcileModal.submit"
  | "payments.refundModal.title"
  | "payments.refundModal.summary"
  | "payments.refundModal.subscriptionWarning"
  | "payments.refundModal.deductCreditsLabel"
  | "payments.refundModal.submit"
  | "payments.pagination"
  | "promos.title"
  | "promos.subtitle"
  | "promos.createButton"
  | "promos.loadError"
  | "promos.saveError"
  | "promos.saveSuccess"
  | "promos.filters.searchPlaceholder"
  | "promos.filters.allStatuses"
  | "promos.filters.statusAria"
  | "promos.filters.searchButton"
  | "promos.table.code"
  | "promos.table.type"
  | "promos.table.typeCredit"
  | "promos.table.typeStripe"
  | "promos.table.creditAmount"
  | "promos.table.scope"
  | "promos.table.stripeSynced"
  | "promos.table.redemptions"
  | "promos.table.granted"
  | "promos.table.breakdown"
  | "promos.table.utilization"
  | "promos.table.expiresAt"
  | "promos.table.status"
  | "promos.table.actions"
  | "promos.table.empty"
  | "promos.table.noExpiry"
  | "promos.stats.breakdownDetail"
  | "promos.actions.edit"
  | "promos.actions.activate"
  | "promos.actions.deactivate"
  | "promos.toggleModal.activateTitle"
  | "promos.toggleModal.deactivateTitle"
  | "promos.formModal.createTitle"
  | "promos.formModal.editTitle"
  | "promos.formModal.codeLabel"
  | "promos.formModal.codePlaceholder"
  | "promos.formModal.promoTypeLabel"
  | "promos.formModal.typeCreditGrant"
  | "promos.formModal.typeStripeDiscount"
  | "promos.formModal.discountTypeLabel"
  | "promos.formModal.discountPercent"
  | "promos.formModal.discountUsd"
  | "promos.formModal.discountValueLabel"
  | "promos.formModal.appliesToLabel"
  | "promos.formModal.appliesSubscription"
  | "promos.formModal.appliesTopup"
  | "promos.formModal.appliesBoth"
  | "promos.formModal.minAmountLabel"
  | "promos.formModal.durationLabel"
  | "promos.formModal.durationOnce"
  | "promos.formModal.durationRepeating"
  | "promos.formModal.durationMonthsLabel"
  | "promos.formModal.invalidStripeFields"
  | "promos.formModal.stripeEditNotice"
  | "promos.formModal.creditAmountLabel"
  | "promos.formModal.maxRedemptionsLabel"
  | "promos.formModal.expiresAtLabel"
  | "promos.formModal.clearExpiryLabel"
  | "promos.formModal.isActiveLabel"
  | "promos.formModal.invalidCode"
  | "promos.formModal.invalidNumbers"
  | "promos.formModal.invalidExpiry"
  | "promos.formModal.minRedemptionsError"
  | "promos.formModal.createSubmit"
  | "promos.formModal.editSubmit"
  | "promos.pagination"
  | "operations.title"
  | "operations.subtitle"
  | "operations.loadError"
  | "operations.saveSuccess"
  | "operations.tabs.liveRooms"
  | "operations.tabs.systemOps"
  | "operations.tabs.auditLogs"
  | "operations.live.searchPlaceholder"
  | "operations.live.searchButton"
  | "operations.live.empty"
  | "operations.live.forceEnd"
  | "operations.live.forceEndTitle"
  | "operations.live.forceEndSuccess"
  | "operations.live.table.room"
  | "operations.live.table.host"
  | "operations.live.table.languages"
  | "operations.live.table.listeners"
  | "operations.live.table.duration"
  | "operations.live.table.actions"
  | "operations.workers.title"
  | "operations.workers.failedExports"
  | "operations.workers.pendingJournals"
  | "operations.workers.inflightJournals"
  | "operations.workers.activeRooms"
  | "operations.workers.redisDegraded"
  | "operations.killswitch.title"
  | "operations.killswitch.textOnlyGlobal"
  | "operations.killswitch.providersLabel"
  | "operations.killswitch.languagesLabel"
  | "operations.killswitch.saveButton"
  | "operations.banner.title"
  | "operations.banner.enabledLabel"
  | "operations.banner.severityLabel"
  | "operations.banner.messageViLabel"
  | "operations.banner.messageEnLabel"
  | "operations.banner.expiresAtLabel"
  | "operations.banner.saveButton"
  | "operations.audit.searchPlaceholder"
  | "operations.audit.actionPlaceholder"
  | "operations.audit.exportCsv"
  | "operations.audit.exportError"
  | "operations.audit.empty"
  | "operations.audit.inspectDiff"
  | "operations.audit.pagination"
  | "operations.audit.table.time"
  | "operations.audit.table.admin"
  | "operations.audit.table.action"
  | "operations.audit.table.target"
  | "operations.audit.table.reason"
  | "operations.audit.table.actions"
  | "operations.diffModal.title"
  | "operations.diffModal.beforeLabel"
  | "operations.diffModal.afterLabel"
  | "operations.diffModal.emptyJson";

export const adminMessages: LocaleMessages<AdminMessageKey> = {
  vi: {
    "shell.brandTitle": "VoiceBridgeAI Admin",
    "shell.roleBadge": "ADMIN",
    "shell.backToDashboard": "Về trang Host",
    "shell.signOut": "Đăng xuất",
    "shell.signOutError": "Không thể đăng xuất lúc này. Vui lòng thử lại.",
    "shell.navLabel": "Điều hướng cổng quản trị",
    "shell.comingSoon": "Sắp có",
    "login.title": "Đăng nhập Cổng Quản trị",
    "login.subtitle": "Chỉ dành cho tài khoản System Admin được cấp quyền.",
    "login.emailLabel": "Email quản trị",
    "login.passwordLabel": "Mật khẩu",
    "login.rememberMe": "Ghi nhớ đăng nhập",
    "login.submit": "Đăng nhập Admin",
    "login.submitting": "Đang xác thực...",
    "login.backToHostLogin": "Đăng nhập tài khoản Host",
    "login.accessDenied": "Tài khoản này không có quyền System Admin.",
    "login.requiredFields": "Vui lòng nhập đầy đủ email và mật khẩu.",
    "login.networkError": "Không thể kết nối máy chủ xác thực. Vui lòng thử lại.",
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
    "hosts.title": "Quản lý Host 360° & Anti-Abuse",
    "hosts.subtitle": "Tra cứu hồ sơ Host, điều chỉnh Credit 3 ngăn, gán gói B2B và quản trị Anti-Abuse.",
    "hosts.tabs.directory": "Danh sách Host",
    "hosts.tabs.antiAbuse": "Anti-Abuse",
    "hosts.filters.searchPlaceholder": "Tìm email, họ tên hoặc Host ID...",
    "hosts.filters.allPlans": "Tất cả gói",
    "hosts.filters.allStatuses": "Tất cả trạng thái",
    "hosts.filters.searchButton": "Tìm kiếm",
    "hosts.table.host": "Host",
    "hosts.table.plan": "Gói",
    "hosts.table.status": "Trạng thái",
    "hosts.table.credits": "Tổng Credit",
    "hosts.table.createdAt": "Ngày tạo",
    "hosts.table.actions": "Thao tác",
    "hosts.table.inspect": "Hồ sơ 360°",
    "hosts.table.empty": "Không tìm thấy tài khoản Host phù hợp.",
    "hosts.pagination": "Trang {page} / {totalPages} ({total} tài khoản)",
    "hosts.prevPage": "Trang trước",
    "hosts.nextPage": "Trang sau",
    "hosts.loadError": "Không thể tải danh sách Host.",
    "hostDetail.backToList": "Quay lại danh sách Host",
    "hostDetail.loadError": "Không thể tải hồ sơ 360° của Host.",
    "hostDetail.suspendAction": "Khóa tài khoản",
    "hostDetail.activateAction": "Mở khóa tài khoản",
    "hostDetail.suspendTitle": "Xác nhận khóa tài khoản Host",
    "hostDetail.activateTitle": "Xác nhận mở khóa tài khoản Host",
    "hostDetail.statusUpdated": "Đã cập nhật trạng thái tài khoản Host.",
    "hostDetail.profileTitle": "Hồ sơ & Thông tin VAT",
    "hostDetail.fullName": "Họ tên",
    "hostDetail.phone": "Số điện thoại",
    "hostDetail.timezone": "Múi giờ",
    "hostDetail.company": "Công ty",
    "hostDetail.taxCode": "Mã số thuế",
    "hostDetail.address": "Địa chỉ",
    "hostDetail.subscriptionTitle": "Gói dịch vụ & B2B",
    "hostDetail.assignPlanAction": "Gán gói B2B",
    "hostDetail.planName": "Gói hiện tại",
    "hostDetail.provider": "Nguồn thanh toán",
    "hostDetail.periodEnd": "Hết hạn chu kỳ",
    "hostDetail.noSubscription": "Chưa có bản ghi gói dịch vụ.",
    "hostDetail.walletTitle": "Ví Credit 3 ngăn",
    "hostDetail.adjustWalletAction": "Cộng / Trừ Credit",
    "hostDetail.promoBucket": "PROMO",
    "hostDetail.planBucket": "PLAN",
    "hostDetail.topupBucket": "TOPUP",
    "hostDetail.totalCredits": "Tổng khả dụng",
    "hostDetail.transactionsTitle": "Giao dịch gần đây",
    "hostDetail.noTransactions": "Chưa có giao dịch thanh toán.",
    "hostDetail.roomsTitle": "Phòng gần đây & Cứu hộ Biên bản",
    "hostDetail.noRooms": "Chưa có phòng nào.",
    "hostDetail.retryExport": "Xuất lại S3",
    "hostDetail.retryExportTitle": "Xác nhận thử xuất lại biên bản S3",
    "hostDetail.retryExportSuccess": "Đã đưa biên bản vào hàng đợi xuất lại.",
    "hostDetail.revokeShareLink": "Thu hồi link",
    "hostDetail.revokeShareLinkTitle": "Xác nhận thu hồi khẩn cấp link chia sẻ",
    "hostDetail.revokeShareLinkSuccess": "Đã thu hồi link chia sẻ.",
    "hostDetail.revokedBadge": "Đã thu hồi",
    "hostDetail.subModal.title": "Gán / Gia hạn gói B2B thủ công",
    "hostDetail.subModal.planLabel": "Chọn gói",
    "hostDetail.subModal.durationLabel": "Thời hạn (ngày)",
    "hostDetail.subModal.grantCreditsLabel": "Cộng kèm Credit hàng tháng của gói vào ngăn PLAN",
    "hostDetail.subModal.reasonLabel": "Lý do kiểm toán (3–1000 ký tự)",
    "hostDetail.subModal.submit": "Lưu gói B2B",
    "hostDetail.subModal.invalidDuration": "Thời hạn phải là số nguyên từ 1 đến 3650 ngày.",
    "hostDetail.subModal.success": "Đã gán gói B2B thành công.",
    "hostDetail.walletModal.title": "Điều chỉnh Credit thủ công theo ngăn",
    "hostDetail.walletModal.bucketLabel": "Ngăn Credit",
    "hostDetail.walletModal.deltaLabel": "Số Credit (+ cộng / - trừ)",
    "hostDetail.walletModal.expiresLabel": "Hạn dùng (ngày, tùy chọn cho PROMO/PLAN)",
    "hostDetail.walletModal.reasonLabel": "Lý do kiểm toán (3–1000 ký tự)",
    "hostDetail.walletModal.submit": "Xác nhận điều chỉnh",
    "hostDetail.walletModal.invalidDelta": "Vui lòng nhập số Credit khác 0.",
    "hostDetail.walletModal.invalidExpires": "Hạn dùng phải là số nguyên từ 1 đến 3650 ngày.",
    "hostDetail.walletModal.success": "Đã cập nhật số dư ví Credit.",
    "antiAbuse.domainsTitle": "Danh sách chặn Email rác (Disposable Domains)",
    "antiAbuse.domainsSubtitle": "Quản lý danh sách domain tùy chỉnh trên Redis bên cạnh danh sách mặc định.",
    "antiAbuse.domainPlaceholder": "vd: tempmail.example",
    "antiAbuse.addDomainButton": "Thêm domain",
    "antiAbuse.addDomainModalTitle": "Xác nhận thêm domain email rác",
    "antiAbuse.removeDomainModalTitle": "Xác nhận gỡ domain khỏi danh sách chặn",
    "antiAbuse.customDomains": "Domain tùy chỉnh (Redis)",
    "antiAbuse.builtinDomains": "Domain mặc định (Hệ thống)",
    "antiAbuse.noCustomDomains": "Chưa có domain tùy chỉnh nào.",
    "antiAbuse.rateLimitsTitle": "IP bị giới hạn đăng ký gói FREE",
    "antiAbuse.noRateLimits": "Hiện không có IP nào đang bị giới hạn đăng ký.",
    "antiAbuse.unblockIp": "Gỡ chặn IP",
    "antiAbuse.unblockIpModalTitle": "Xác nhận gỡ chặn IP rate-limit",
    "antiAbuse.cooldownsTitle": "Cooldown tài khoản đã xóa (7 ngày)",
    "antiAbuse.cooldownEmailPlaceholder": "Tìm chính xác theo email...",
    "antiAbuse.searchCooldown": "Tra cứu",
    "antiAbuse.noCooldowns": "Không có bản ghi cooldown đang hoạt động.",
    "antiAbuse.clearCooldown": "Gỡ cooldown",
    "antiAbuse.clearCooldownModalTitle": "Xác nhận gỡ sớm cooldown đăng ký lại",
    "antiAbuse.loadError": "Không thể tải dữ liệu Anti-Abuse.",
    "antiAbuse.actionSuccess": "Đã cập nhật cấu hình Anti-Abuse.",
    "plansPricing.title": "Quản trị Gói, Credit Packs & Bảng Giá Động",
    "plansPricing.subtitle": "Cấu hình 4 gói dịch vụ + entitlements (tự xóa cache Redis), 3 Credit Packs và đơn giá Credit/tỷ giá VND.",
    "plansPricing.loadError": "Không thể tải cấu hình gói và bảng giá.",
    "plansPricing.saveSuccess": "Đã lưu cấu hình thành công.",
    "plansPricing.tabs.plans": "4 Gói & Entitlements",
    "plansPricing.tabs.packs": "Credit Packs",
    "plansPricing.tabs.pricing": "Bảng giá Động & Tỷ giá",
    "plansPricing.editAction": "Chỉnh sửa",
    "plansPricing.active": "Đang bật",
    "plansPricing.inactive": "Đang tắt",
    "plansPricing.planModal.title": "Chỉnh sửa Gói dịch vụ",
    "plansPricing.planModal.nameLabel": "Tên gói",
    "plansPricing.planModal.priceLabel": "Giá cố định (USD)",
    "plansPricing.planModal.monthlyCreditsLabel": "Credit hàng tháng",
    "plansPricing.planModal.bonusLabel": "Top-up Bonus (%)",
    "plansPricing.planModal.isActiveLabel": "Kích hoạt gói",
    "plansPricing.planModal.entitlementsLabel": "Entitlements (JSON)",
    "plansPricing.planModal.invalidJson": "JSON entitlements không hợp lệ.",
    "plansPricing.planModal.invalidNumber": "Vui lòng nhập giá, Credit và % bonus hợp lệ.",
    "plansPricing.planModal.submit": "Lưu gói",
    "plansPricing.packModal.title": "Chỉnh sửa Credit Pack",
    "plansPricing.packModal.nameLabel": "Tên gói Credit",
    "plansPricing.packModal.priceLabel": "Giá bán (USD)",
    "plansPricing.packModal.creditsLabel": "Base Credits",
    "plansPricing.packModal.isActiveLabel": "Kích hoạt Pack",
    "plansPricing.packModal.invalidNumber": "Giá bán và Base Credits phải lớn hơn 0.",
    "plansPricing.packModal.submit": "Lưu Pack",
    "plansPricing.pricingForm.title": "Phát hành Phiên bản Bảng giá Mới",
    "plansPricing.pricingForm.vndRateLabel": "Tỷ giá USD -> VND",
    "plansPricing.pricingForm.invalidNumbers":
      "Vui lòng nhập đơn giá Credit/COGS hợp lệ (STT/MT/TTS > 0, các mục khác >= 0) và tỷ giá VND nguyên từ 1.000 đến 1.000.000.",
    "plansPricing.pricingForm.publishButton": "Phát hành phiên bản mới",
    "plansPricing.pricingForm.historyTitle": "Lịch sử Phiên bản Bảng giá",
    "plansPricing.table.code": "Mã",
    "plansPricing.table.name": "Tên",
    "plansPricing.table.priceUsd": "Giá (USD)",
    "plansPricing.table.monthlyCredits": "Credit hàng tháng",
    "plansPricing.table.bonusPct": "Thưởng nạp %",
    "plansPricing.table.baseCredits": "Credit gốc",
    "plansPricing.table.status": "Trạng thái",
    "plansPricing.history.version": "Phiên bản",
    "plansPricing.history.rates": "STT / MT / TTS (Cr)",
    "plansPricing.history.fxRate": "USD -> VND",
    "plansPricing.history.reason": "Lý do",
    "plansPricing.pricingForm.baseCreditsLabel": "Mặc định 1 ngôn ngữ (Cr / phút)",
    "plansPricing.pricingForm.extraLangCreditsLabel": "Ngôn ngữ thêm (Cr / phút)",
    "plansPricing.pricingForm.sttCreditsLabel": "STT (Cr / phút)",
    "plansPricing.pricingForm.mtCreditsLabel": "MT (Cr / 1k ký tự)",
    "plansPricing.pricingForm.ttsCreditsLabel": "TTS (Cr / 1k ký tự)",
    "plansPricing.pricingForm.listenerCreditsLabel": "Người nghe (Cr / 100 phút)",
    "plansPricing.pricingForm.aiSummaryProLabel": "AI Summary Pro (Cr)",
    "plansPricing.pricingForm.aiSummaryBusinessLabel": "AI Summary Business+ (Cr)",
    "plansPricing.pricingForm.sttCogsLabel": "STT COGS ($/phút)",
    "plansPricing.pricingForm.mtCogsLabel": "MT COGS ($/1k ký tự)",
    "plansPricing.pricingForm.ttsCogsLabel": "TTS COGS ($/1k ký tự)",
    "plansPricing.pricingForm.fanoutCogsLabel": "Fan-out COGS ($/100 phút)",
    "payments.title": "Đối soát Thanh toán, Khớp tay VietQR & Hoàn tiền",
    "payments.subtitle":
      "Tra cứu giao dịch toàn sàn, khớp lệnh chuyển khoản VietQR thủ công, hoàn tiền Stripe/VietQR và xuất CSV kế toán kèm thông tin VAT.",
    "payments.loadError": "Không thể tải danh sách giao dịch thanh toán.",
    "payments.exportCsv": "Xuất CSV (VAT)",
    "payments.exportError": "Không thể xuất file CSV giao dịch.",
    "payments.filters.searchPlaceholder": "Tìm mã giao dịch, email hoặc tên Host...",
    "payments.filters.allProviders": "Tất cả cổng",
    "payments.filters.allStatuses": "Tất cả trạng thái",
    "payments.filters.providerAria": "Lọc theo cổng thanh toán",
    "payments.filters.statusAria": "Lọc theo trạng thái",
    "payments.filters.searchButton": "Lọc",
    "payments.table.transaction": "Giao dịch",
    "payments.table.host": "Host & VAT",
    "payments.table.providerType": "Cổng / Loại",
    "payments.table.amount": "Số tiền (USD)",
    "payments.table.credits": "Credits",
    "payments.table.status": "Trạng thái",
    "payments.table.reference": "Mã sao kê / Refund",
    "payments.reviewFlag.LATE_TRANSFER": "Chuyển khoản trễ",
    "payments.reviewFlag.AMOUNT_MISMATCH": "Sai số tiền",
    "payments.reviewFlag.OVERPAID": "Chuyển dư",
    "payments.reviewFlag.DUPLICATE_TRANSFER": "Chuyển trùng mã",
    "payments.reviewFlag.HOST_DELETED": "Host đã xóa, cần hoàn tiền",
    "payments.reviewFlag.STRIPE_CANCEL_PENDING": "Chưa hủy được Stripe",
    "payments.reviewFlag.PROMO_REUSED": "Mã giảm giá bị dùng lại",
    "payments.table.actions": "Thao tác",
    "payments.table.empty": "Không có giao dịch nào phù hợp bộ lọc.",
    "payments.actions.reconcile": "Khớp tay VietQR",
    "payments.actions.refund": "Hoàn tiền",
    "payments.reconcileSuccess": "Đã khớp lệnh VietQR và cộng quyền lợi thành công.",
    "payments.reconcileError": "Không thể khớp lệnh VietQR.",
    "payments.refundSuccess": "Đã hoàn tiền giao dịch thành công.",
    "payments.refundError": "Không thể hoàn tiền giao dịch.",
    "payments.reconcileModal.title": "Khớp lệnh VietQR thủ công",
    "payments.reconcileModal.bankRefLabel": "Mã giao dịch sao kê ngân hàng (Bank Ref Code)",
    "payments.reconcileModal.bankRefPlaceholder": "vd: FT2634500192...",
    "payments.reconcileModal.invalidBankRef": "Mã sao kê ngân hàng phải có ít nhất 2 ký tự.",
    "payments.reconcileModal.submit": "Xác nhận khớp lệnh",
    "payments.refundModal.title": "Xác nhận Hoàn tiền Giao dịch",
    "payments.refundModal.summary": "{txId} · {provider} · ${amount} ({credits} Cr)",
    "payments.refundModal.subscriptionWarning":
      "Lưu ý: Hoàn tiền không tự động hạ gói dịch vụ của Host. Vui lòng kiểm tra và cập nhật gói tại Hồ sơ 360° nếu cần.",
    "payments.refundModal.deductCreditsLabel": "Thu hồi lại Credit đã cấp từ ví Host (tối đa theo số dư hiện có)",
    "payments.refundModal.submit": "Thực hiện hoàn tiền",
    "payments.pagination": "Trang {page} / {totalPages} ({total} giao dịch)",
    "promos.title": "Quản lý Mã Khuyến mãi & Hiệu quả Chiến dịch",
    "promos.subtitle": "Tạo, chỉnh sửa, bật/tắt tức thì mã Promo và theo dõi tỷ lệ Credit thực dùng so với hết hạn.",
    "promos.createButton": "Tạo mã Promo",
    "promos.loadError": "Không thể tải danh sách mã khuyến mãi.",
    "promos.saveError": "Không thể lưu cấu hình mã khuyến mãi.",
    "promos.saveSuccess": "Đã cập nhật mã khuyến mãi thành công.",
    "promos.filters.searchPlaceholder": "Tìm theo mã Promo...",
    "promos.filters.allStatuses": "Tất cả trạng thái",
    "promos.filters.statusAria": "Lọc theo trạng thái kích hoạt",
    "promos.filters.searchButton": "Lọc",
    "promos.table.code": "Mã Promo",
    "promos.table.type": "Loại",
    "promos.table.typeCredit": "Tặng Credit",
    "promos.table.typeStripe": "Giảm giá Stripe",
    "promos.table.creditAmount": "Giá trị",
    "promos.table.scope": "Phạm vi",
    "promos.table.stripeSynced": "Đã đồng bộ Stripe",
    "promos.table.redemptions": "Lượt đổi",
    "promos.table.granted": "Tổng đã tặng",
    "promos.table.breakdown": "Đã dùng / Còn lại / Hết hạn",
    "promos.table.utilization": "Tỷ lệ dùng",
    "promos.table.expiresAt": "Hạn dùng",
    "promos.table.status": "Trạng thái",
    "promos.table.actions": "Thao tác",
    "promos.table.empty": "Chưa có mã khuyến mãi nào phù hợp bộ lọc.",
    "promos.table.noExpiry": "Không giới hạn",
    "promos.stats.breakdownDetail": "{consumed} dùng · {active} còn · {expired} hết hạn",
    "promos.actions.edit": "Sửa",
    "promos.actions.activate": "Bật mã",
    "promos.actions.deactivate": "Tắt mã",
    "promos.toggleModal.activateTitle": "Xác nhận bật mã khuyến mãi",
    "promos.toggleModal.deactivateTitle": "Xác nhận tắt mã khuyến mãi",
    "promos.formModal.createTitle": "Tạo mã khuyến mãi mới",
    "promos.formModal.editTitle": "Chỉnh sửa mã khuyến mãi",
    "promos.formModal.codeLabel": "Mã Promo (3-32 ký tự A-Z, 0-9, -, _)",
    "promos.formModal.codePlaceholder": "vd: WELCOME_2026",
    "promos.formModal.promoTypeLabel": "Loại mã khuyến mãi",
    "promos.formModal.typeCreditGrant": "Tặng Credit vào ví (nội bộ)",
    "promos.formModal.typeStripeDiscount": "Giảm giá Stripe Checkout",
    "promos.formModal.discountTypeLabel": "Kiểu giảm giá",
    "promos.formModal.discountPercent": "Theo phần trăm (%)",
    "promos.formModal.discountUsd": "Số tiền cố định (USD)",
    "promos.formModal.discountValueLabel": "Mức giảm",
    "promos.formModal.appliesToLabel": "Áp dụng cho",
    "promos.formModal.appliesSubscription": "Chỉ gói Subscription",
    "promos.formModal.appliesTopup": "Chỉ nạp Credit Top-up",
    "promos.formModal.appliesBoth": "Cả Subscription & Top-up",
    "promos.formModal.minAmountLabel": "Đơn tối thiểu USD (tùy chọn)",
    "promos.formModal.durationLabel": "Chu kỳ giảm Subscription",
    "promos.formModal.durationOnce": "Chỉ kỳ đầu (once)",
    "promos.formModal.durationRepeating": "Lặp lại nhiều tháng (repeating)",
    "promos.formModal.durationMonthsLabel": "Số tháng lặp (1-12)",
    "promos.formModal.invalidStripeFields": "Mức giảm (% từ 1-100 hoặc USD > 0) và số tháng lặp (1-12) phải hợp lệ.",
    "promos.formModal.stripeEditNotice": "Stripe không cho phép đổi giới hạn lượt hoặc ngày hết hạn sau khi tạo mã. Bạn có thể bật/tắt trạng thái kích hoạt bên dưới.",
    "promos.formModal.creditAmountLabel": "Số Credit tặng mỗi lượt",
    "promos.formModal.maxRedemptionsLabel": "Giới hạn lượt đổi tối đa",
    "promos.formModal.expiresAtLabel": "Thời điểm hết hạn (tùy chọn)",
    "promos.formModal.clearExpiryLabel": "Xóa ngày hết hạn (chạy không giới hạn thời gian)",
    "promos.formModal.isActiveLabel": "Kích hoạt mã ngay",
    "promos.formModal.invalidCode": "Mã Promo phải dài 3-32 ký tự, chỉ gồm chữ, số, dấu gạch ngang hoặc gạch dưới.",
    "promos.formModal.invalidNumbers": "Số Credit (> 0) và giới hạn lượt đổi (số nguyên 1..1.000.000) phải hợp lệ.",
    "promos.formModal.invalidExpiry": "Ngày hết hạn không hợp lệ.",
    "promos.formModal.minRedemptionsError": "Giới hạn lượt đổi không được nhỏ hơn số lượt đã dùng ({used}).",
    "promos.formModal.createSubmit": "Tạo mã",
    "promos.formModal.editSubmit": "Lưu thay đổi",
    "promos.pagination": "Trang {page} / {totalPages} ({total} mã)",
    "operations.title": "Vận hành Live, AI Kill-switch & Audit Logs",
    "operations.subtitle": "Giám sát phòng đang chạy, đóng khẩn cấp, bật Text-only fallback, cấu hình banner hệ thống và tra cứu Audit Log bất biến.",
    "operations.loadError": "Không thể tải dữ liệu vận hành hệ thống.",
    "operations.saveSuccess": "Đã cập nhật cấu hình vận hành thành công.",
    "operations.tabs.liveRooms": "Phòng Live",
    "operations.tabs.systemOps": "AI Kill-switch, Banner & Workers",
    "operations.tabs.auditLogs": "Nhật ký Audit",
    "operations.live.searchPlaceholder": "Tìm mã phòng, tiêu đề hoặc email Host...",
    "operations.live.searchButton": "Tìm",
    "operations.live.empty": "Hiện không có phòng nào đang chạy.",
    "operations.live.forceEnd": "Đóng khẩn cấp",
    "operations.live.forceEndTitle": "Xác nhận đóng khẩn cấp phòng đang chạy",
    "operations.live.forceEndSuccess": "Đã đóng khẩn cấp phòng và ghi Audit Log.",
    "operations.live.table.room": "Phòng",
    "operations.live.table.host": "Host",
    "operations.live.table.languages": "Ngôn ngữ & TTS",
    "operations.live.table.listeners": "Người nghe",
    "operations.live.table.duration": "Thời lượng",
    "operations.live.table.actions": "Thao tác",
    "operations.workers.title": "Sức khỏe Background Workers & Redis",
    "operations.workers.failedExports": "Biên bản S3 lỗi",
    "operations.workers.pendingJournals": "Billing Journals chờ flush",
    "operations.workers.inflightJournals": "Journals đang xử lý",
    "operations.workers.activeRooms": "Phòng ACTIVE",
    "operations.workers.redisDegraded": "Redis không phản hồi — số liệu journal có thể không đầy đủ",
    "operations.killswitch.title": "AI Provider Kill-switch (Hạ nhanh về Text-only)",
    "operations.killswitch.textOnlyGlobal": "Bật chế độ Text-only toàn sàn (tắt toàn bộ TTS)",
    "operations.killswitch.providersLabel": "Ngắt TTS theo Provider",
    "operations.killswitch.languagesLabel": "Ngắt TTS theo ngôn ngữ cụ thể",
    "operations.killswitch.saveButton": "Lưu cấu hình Kill-switch",
    "operations.banner.title": "Banner Thông báo Bảo trì / Sự cố Toàn sàn",
    "operations.banner.enabledLabel": "Hiển thị Banner công khai",
    "operations.banner.severityLabel": "Mức độ",
    "operations.banner.messageViLabel": "Nội dung Tiếng Việt",
    "operations.banner.messageEnLabel": "Nội dung Tiếng Anh",
    "operations.banner.expiresAtLabel": "Tự ẩn sau (tùy chọn)",
    "operations.banner.saveButton": "Lưu System Banner",
    "operations.audit.searchPlaceholder": "Tìm action, target, email hoặc lý do...",
    "operations.audit.actionPlaceholder": "Lọc action (vd: ROOM_FORCE_END)",
    "operations.audit.exportCsv": "Xuất CSV Audit",
    "operations.audit.exportError": "Không thể xuất file CSV Audit Log.",
    "operations.audit.empty": "Không có bản ghi Audit Log nào phù hợp.",
    "operations.audit.inspectDiff": "Xem Diff",
    "operations.audit.pagination": "Trang {page} / {totalPages} ({total} bản ghi)",
    "operations.audit.table.time": "Thời gian",
    "operations.audit.table.admin": "Admin",
    "operations.audit.table.action": "Hành động",
    "operations.audit.table.target": "Đối tượng",
    "operations.audit.table.reason": "Lý do",
    "operations.audit.table.actions": "Chi tiết",
    "operations.diffModal.title": "Chi tiết Thay đổi Audit Log",
    "operations.diffModal.beforeLabel": "Trạng thái trước (Before)",
    "operations.diffModal.afterLabel": "Trạng thái sau (After)",
    "operations.diffModal.emptyJson": "Không có dữ liệu",
  },
  en: {
    "shell.brandTitle": "VoiceBridgeAI Admin",
    "shell.roleBadge": "ADMIN",
    "shell.backToDashboard": "Host Dashboard",
    "shell.signOut": "Sign out",
    "shell.signOutError": "Unable to sign out right now. Please try again.",
    "shell.navLabel": "Admin portal navigation",
    "shell.comingSoon": "Soon",
    "login.title": "Admin Portal Sign In",
    "login.subtitle": "Restricted to authorized System Administrator accounts.",
    "login.emailLabel": "Admin Email",
    "login.passwordLabel": "Password",
    "login.rememberMe": "Remember me",
    "login.submit": "Sign In to Admin",
    "login.submitting": "Signing in...",
    "login.backToHostLogin": "Go to Host Sign In",
    "login.accessDenied": "This account does not have System Administrator privileges.",
    "login.requiredFields": "Please enter both email and password.",
    "login.networkError": "Unable to reach authentication server. Please try again.",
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
    "hosts.title": "Hosts 360° & Anti-Abuse",
    "hosts.subtitle": "Inspect host profiles, adjust 3-bucket credits, assign B2B plans, and manage anti-abuse rules.",
    "hosts.tabs.directory": "Hosts Directory",
    "hosts.tabs.antiAbuse": "Anti-Abuse",
    "hosts.filters.searchPlaceholder": "Search by email, name, or Host ID...",
    "hosts.filters.allPlans": "All plans",
    "hosts.filters.allStatuses": "All statuses",
    "hosts.filters.searchButton": "Search",
    "hosts.table.host": "Host",
    "hosts.table.plan": "Plan",
    "hosts.table.status": "Status",
    "hosts.table.credits": "Total Credits",
    "hosts.table.createdAt": "Created",
    "hosts.table.actions": "Actions",
    "hosts.table.inspect": "360° View",
    "hosts.table.empty": "No matching host accounts found.",
    "hosts.pagination": "Page {page} of {totalPages} ({total} accounts)",
    "hosts.prevPage": "Previous",
    "hosts.nextPage": "Next",
    "hosts.loadError": "Unable to load host directory.",
    "hostDetail.backToList": "Back to Hosts",
    "hostDetail.loadError": "Unable to load host 360° profile.",
    "hostDetail.suspendAction": "Suspend Account",
    "hostDetail.activateAction": "Activate Account",
    "hostDetail.suspendTitle": "Confirm Host Account Suspension",
    "hostDetail.activateTitle": "Confirm Host Account Activation",
    "hostDetail.statusUpdated": "Host account status updated.",
    "hostDetail.profileTitle": "Profile & VAT Billing",
    "hostDetail.fullName": "Full Name",
    "hostDetail.phone": "Phone",
    "hostDetail.timezone": "Timezone",
    "hostDetail.company": "Company",
    "hostDetail.taxCode": "Tax Code",
    "hostDetail.address": "Address",
    "hostDetail.subscriptionTitle": "Subscription & B2B",
    "hostDetail.assignPlanAction": "Assign B2B Plan",
    "hostDetail.planName": "Current Plan",
    "hostDetail.provider": "Provider",
    "hostDetail.periodEnd": "Period End",
    "hostDetail.noSubscription": "No subscription record found.",
    "hostDetail.walletTitle": "3-Bucket Credit Wallet",
    "hostDetail.adjustWalletAction": "Adjust Credits",
    "hostDetail.promoBucket": "PROMO",
    "hostDetail.planBucket": "PLAN",
    "hostDetail.topupBucket": "TOPUP",
    "hostDetail.totalCredits": "Total Available",
    "hostDetail.transactionsTitle": "Recent Transactions",
    "hostDetail.noTransactions": "No payment transactions found.",
    "hostDetail.roomsTitle": "Recent Rooms & Transcript Rescue",
    "hostDetail.noRooms": "No rooms found.",
    "hostDetail.retryExport": "Retry S3 Export",
    "hostDetail.retryExportTitle": "Confirm Transcript Export Retry",
    "hostDetail.retryExportSuccess": "Transcript export re-queued.",
    "hostDetail.revokeShareLink": "Revoke Link",
    "hostDetail.revokeShareLinkTitle": "Confirm Emergency Share Link Revocation",
    "hostDetail.revokeShareLinkSuccess": "Share link revoked.",
    "hostDetail.revokedBadge": "Revoked",
    "hostDetail.subModal.title": "Assign / Extend Manual B2B Plan",
    "hostDetail.subModal.planLabel": "Plan",
    "hostDetail.subModal.durationLabel": "Duration (days)",
    "hostDetail.subModal.grantCreditsLabel": "Also grant plan monthly credits into PLAN bucket",
    "hostDetail.subModal.reasonLabel": "Audit reason (3–1000 characters)",
    "hostDetail.subModal.submit": "Assign B2B Plan",
    "hostDetail.subModal.invalidDuration": "Duration must be an integer between 1 and 3650 days.",
    "hostDetail.subModal.success": "B2B subscription assigned.",
    "hostDetail.walletModal.title": "Manual 3-Bucket Wallet Adjustment",
    "hostDetail.walletModal.bucketLabel": "Bucket",
    "hostDetail.walletModal.deltaLabel": "Credits delta (+ credit / - debit)",
    "hostDetail.walletModal.expiresLabel": "Expiry (days, optional for PROMO/PLAN)",
    "hostDetail.walletModal.reasonLabel": "Audit reason (3–1000 characters)",
    "hostDetail.walletModal.submit": "Apply Adjustment",
    "hostDetail.walletModal.invalidDelta": "Please enter a non-zero credit delta.",
    "hostDetail.walletModal.invalidExpires": "Expiry must be an integer between 1 and 3650 days.",
    "hostDetail.walletModal.success": "Wallet balance adjusted.",
    "antiAbuse.domainsTitle": "Disposable Email Blocklist",
    "antiAbuse.domainsSubtitle": "Manage custom Redis-backed disposable domains alongside built-in domains.",
    "antiAbuse.domainPlaceholder": "e.g. tempmail.example",
    "antiAbuse.addDomainButton": "Add domain",
    "antiAbuse.addDomainModalTitle": "Confirm Adding Disposable Domain",
    "antiAbuse.removeDomainModalTitle": "Confirm Removing Disposable Domain",
    "antiAbuse.customDomains": "Custom Domains (Redis)",
    "antiAbuse.builtinDomains": "Built-in Domains",
    "antiAbuse.noCustomDomains": "No custom domains configured.",
    "antiAbuse.rateLimitsTitle": "Rate-Limited Registration IPs",
    "antiAbuse.noRateLimits": "No registration IPs are currently rate-limited.",
    "antiAbuse.unblockIp": "Unblock IP",
    "antiAbuse.unblockIpModalTitle": "Confirm IP Rate-Limit Removal",
    "antiAbuse.cooldownsTitle": "Deleted Account Cooldowns (7-Day)",
    "antiAbuse.cooldownEmailPlaceholder": "Lookup by exact email...",
    "antiAbuse.searchCooldown": "Lookup",
    "antiAbuse.noCooldowns": "No active deleted-account cooldowns found.",
    "antiAbuse.clearCooldown": "Clear Cooldown",
    "antiAbuse.clearCooldownModalTitle": "Confirm Early Cooldown Removal",
    "antiAbuse.loadError": "Unable to load anti-abuse data.",
    "antiAbuse.actionSuccess": "Anti-abuse configuration updated.",
    "plansPricing.title": "Plans, Credit Packs & Dynamic Pricing",
    "plansPricing.subtitle": "Manage 4 fixed plans + entitlements (auto-invalidates Redis), 3 credit packs, and versioned Credit/VND pricing.",
    "plansPricing.loadError": "Unable to load plans and pricing configuration.",
    "plansPricing.saveSuccess": "Configuration updated successfully.",
    "plansPricing.tabs.plans": "Plans & Entitlements",
    "plansPricing.tabs.packs": "Credit Packs",
    "plansPricing.tabs.pricing": "Dynamic Pricing & FX",
    "plansPricing.editAction": "Edit",
    "plansPricing.active": "Active",
    "plansPricing.inactive": "Inactive",
    "plansPricing.planModal.title": "Edit Subscription Plan",
    "plansPricing.planModal.nameLabel": "Plan Name",
    "plansPricing.planModal.priceLabel": "Fixed Price (USD)",
    "plansPricing.planModal.monthlyCreditsLabel": "Monthly Credits",
    "plansPricing.planModal.bonusLabel": "Top-up Bonus (%)",
    "plansPricing.planModal.isActiveLabel": "Plan Active",
    "plansPricing.planModal.entitlementsLabel": "Entitlements (JSON)",
    "plansPricing.planModal.invalidJson": "Entitlements must be a valid JSON object.",
    "plansPricing.planModal.invalidNumber": "Please enter valid price, credits, and bonus %.",
    "plansPricing.planModal.submit": "Save Plan",
    "plansPricing.packModal.title": "Edit Credit Pack",
    "plansPricing.packModal.nameLabel": "Pack Name",
    "plansPricing.packModal.priceLabel": "Price (USD)",
    "plansPricing.packModal.creditsLabel": "Base Credits",
    "plansPricing.packModal.isActiveLabel": "Pack Active",
    "plansPricing.packModal.invalidNumber": "Price and Base Credits must be greater than 0.",
    "plansPricing.packModal.submit": "Save Pack",
    "plansPricing.pricingForm.title": "Publish New Pricing Version",
    "plansPricing.pricingForm.vndRateLabel": "USD -> VND Rate",
    "plansPricing.pricingForm.invalidNumbers":
      "Please enter valid Credit/COGS rates (STT/MT/TTS > 0, others >= 0) and an integer VND rate between 1,000 and 1,000,000.",
    "plansPricing.pricingForm.publishButton": "Publish New Version",
    "plansPricing.pricingForm.historyTitle": "Pricing Version History",
    "plansPricing.table.code": "Code",
    "plansPricing.table.name": "Name",
    "plansPricing.table.priceUsd": "Price (USD)",
    "plansPricing.table.monthlyCredits": "Monthly Credits",
    "plansPricing.table.bonusPct": "Bonus %",
    "plansPricing.table.baseCredits": "Base Credits",
    "plansPricing.table.status": "Status",
    "plansPricing.history.version": "Version",
    "plansPricing.history.rates": "STT / MT / TTS (Cr)",
    "plansPricing.history.fxRate": "USD -> VND",
    "plansPricing.history.reason": "Reason",
    "plansPricing.pricingForm.baseCreditsLabel": "Base 1-lang rate (Cr / min)",
    "plansPricing.pricingForm.extraLangCreditsLabel": "Extra lang rate (Cr / min)",
    "plansPricing.pricingForm.sttCreditsLabel": "STT Cr / min",
    "plansPricing.pricingForm.mtCreditsLabel": "MT Cr / 1k chars",
    "plansPricing.pricingForm.ttsCreditsLabel": "TTS Cr / 1k chars",
    "plansPricing.pricingForm.listenerCreditsLabel": "Listeners Cr / 100 min",
    "plansPricing.pricingForm.aiSummaryProLabel": "AI Summary Pro (Cr)",
    "plansPricing.pricingForm.aiSummaryBusinessLabel": "AI Summary Business+ (Cr)",
    "plansPricing.pricingForm.sttCogsLabel": "STT COGS ($/min)",
    "plansPricing.pricingForm.mtCogsLabel": "MT COGS ($/1k)",
    "plansPricing.pricingForm.ttsCogsLabel": "TTS COGS ($/1k)",
    "plansPricing.pricingForm.fanoutCogsLabel": "Fan-out COGS ($/100m)",
    "payments.title": "Payments Reconciliation, VietQR & Refunds",
    "payments.subtitle":
      "Search platform transactions, manually reconcile VietQR transfers, issue Stripe/VietQR refunds, and export accounting/VAT CSV.",
    "payments.loadError": "Unable to load payment transactions.",
    "payments.exportCsv": "Export CSV (VAT)",
    "payments.exportError": "Unable to export transactions CSV.",
    "payments.filters.searchPlaceholder": "Search tx ID, host email, or name...",
    "payments.filters.allProviders": "All providers",
    "payments.filters.allStatuses": "All statuses",
    "payments.filters.providerAria": "Filter by provider",
    "payments.filters.statusAria": "Filter by status",
    "payments.filters.searchButton": "Filter",
    "payments.table.transaction": "Transaction",
    "payments.table.host": "Host & VAT",
    "payments.table.providerType": "Provider / Type",
    "payments.table.amount": "Amount (USD)",
    "payments.table.credits": "Credits",
    "payments.table.status": "Status",
    "payments.table.reference": "Bank Ref / Refund",
    "payments.reviewFlag.LATE_TRANSFER": "Late transfer",
    "payments.reviewFlag.AMOUNT_MISMATCH": "Amount mismatch",
    "payments.reviewFlag.OVERPAID": "Overpaid",
    "payments.reviewFlag.DUPLICATE_TRANSFER": "Duplicate transfer",
    "payments.reviewFlag.HOST_DELETED": "Host deleted, refund",
    "payments.reviewFlag.STRIPE_CANCEL_PENDING": "Stripe cancel pending",
    "payments.reviewFlag.PROMO_REUSED": "Promo code reused",
    "payments.table.actions": "Actions",
    "payments.table.empty": "No transactions match the current filters.",
    "payments.actions.reconcile": "Reconcile VietQR",
    "payments.actions.refund": "Refund",
    "payments.reconcileSuccess": "VietQR transaction reconciled and fulfilled.",
    "payments.reconcileError": "Unable to reconcile VietQR transaction.",
    "payments.refundSuccess": "Transaction refunded successfully.",
    "payments.refundError": "Unable to refund transaction.",
    "payments.reconcileModal.title": "Manual VietQR Reconciliation",
    "payments.reconcileModal.bankRefLabel": "Bank Statement Reference Code",
    "payments.reconcileModal.bankRefPlaceholder": "e.g. FT2634500192...",
    "payments.reconcileModal.invalidBankRef": "Bank reference code must be at least 2 characters.",
    "payments.reconcileModal.submit": "Confirm Reconcile",
    "payments.refundModal.title": "Confirm Transaction Refund",
    "payments.refundModal.summary": "{txId} · {provider} · ${amount} ({credits} Cr)",
    "payments.refundModal.subscriptionWarning":
      "Note: Refunding does not automatically downgrade the host's active subscription. Update their plan in Host 360° if needed.",
    "payments.refundModal.deductCreditsLabel": "Claw back granted credits from host wallet (capped to current balance)",
    "payments.refundModal.submit": "Issue Refund",
    "payments.pagination": "Page {page} of {totalPages} ({total} transactions)",
    "promos.title": "Promo Codes & Campaign Analytics",
    "promos.subtitle": "Create, edit, toggle promo codes in real time, and track granted vs. consumed/expired credits.",
    "promos.createButton": "Create Promo",
    "promos.loadError": "Unable to load promo codes.",
    "promos.saveError": "Unable to save promo code.",
    "promos.saveSuccess": "Promo code updated successfully.",
    "promos.filters.searchPlaceholder": "Search promo code...",
    "promos.filters.allStatuses": "All statuses",
    "promos.filters.statusAria": "Filter by active status",
    "promos.filters.searchButton": "Filter",
    "promos.table.code": "Code",
    "promos.table.type": "Type",
    "promos.table.typeCredit": "Credit Grant",
    "promos.table.typeStripe": "Stripe Discount",
    "promos.table.creditAmount": "Value",
    "promos.table.scope": "Scope",
    "promos.table.stripeSynced": "Stripe Synced",
    "promos.table.redemptions": "Redemptions",
    "promos.table.granted": "Total Granted",
    "promos.table.breakdown": "Consumed / Active / Expired",
    "promos.table.utilization": "Utilization",
    "promos.table.expiresAt": "Expires",
    "promos.table.status": "Status",
    "promos.table.actions": "Actions",
    "promos.table.empty": "No promo codes match the current filters.",
    "promos.table.noExpiry": "No expiry",
    "promos.stats.breakdownDetail": "{consumed} used · {active} active · {expired} expired",
    "promos.actions.edit": "Edit",
    "promos.actions.activate": "Activate",
    "promos.actions.deactivate": "Deactivate",
    "promos.toggleModal.activateTitle": "Confirm Promo Activation",
    "promos.toggleModal.deactivateTitle": "Confirm Promo Deactivation",
    "promos.formModal.createTitle": "Create Promo Code",
    "promos.formModal.editTitle": "Edit Promo Code",
    "promos.formModal.codeLabel": "Promo Code (3-32 chars A-Z, 0-9, -, _)",
    "promos.formModal.codePlaceholder": "e.g. WELCOME_2026",
    "promos.formModal.promoTypeLabel": "Promo Code Type",
    "promos.formModal.typeCreditGrant": "Wallet Credit Grant (Internal)",
    "promos.formModal.typeStripeDiscount": "Stripe Checkout Discount",
    "promos.formModal.discountTypeLabel": "Discount Type",
    "promos.formModal.discountPercent": "Percentage (%)",
    "promos.formModal.discountUsd": "Fixed Amount (USD)",
    "promos.formModal.discountValueLabel": "Discount Value",
    "promos.formModal.appliesToLabel": "Applies To",
    "promos.formModal.appliesSubscription": "Subscription Only",
    "promos.formModal.appliesTopup": "Top-up Packs Only",
    "promos.formModal.appliesBoth": "Both Subscription & Top-up",
    "promos.formModal.minAmountLabel": "Minimum Order USD (optional)",
    "promos.formModal.durationLabel": "Subscription Discount Duration",
    "promos.formModal.durationOnce": "First cycle only (once)",
    "promos.formModal.durationRepeating": "Repeating months (repeating)",
    "promos.formModal.durationMonthsLabel": "Duration Months (1-12)",
    "promos.formModal.invalidStripeFields": "Discount value (% 1-100 or USD > 0) and repeating months (1-12) must be valid.",
    "promos.formModal.stripeEditNotice": "Stripe locks max redemptions and expiry after creation. You can still toggle active status below.",
    "promos.formModal.creditAmountLabel": "Credits per Redemption",
    "promos.formModal.maxRedemptionsLabel": "Max Redemptions",
    "promos.formModal.expiresAtLabel": "Expires At (optional)",
    "promos.formModal.clearExpiryLabel": "Clear expiry date (never expires)",
    "promos.formModal.isActiveLabel": "Active immediately",
    "promos.formModal.invalidCode": "Promo code must be 3-32 characters (letters, digits, - or _).",
    "promos.formModal.invalidNumbers": "Credits (> 0) and max redemptions (integer 1..1,000,000) must be valid.",
    "promos.formModal.invalidExpiry": "Invalid expiry date.",
    "promos.formModal.minRedemptionsError": "Max redemptions cannot be lower than already redeemed count ({used}).",
    "promos.formModal.createSubmit": "Create Promo",
    "promos.formModal.editSubmit": "Save Changes",
    "promos.pagination": "Page {page} of {totalPages} ({total} promos)",
    "operations.title": "Live Operations, AI Kill-switch & Audit Logs",
    "operations.subtitle": "Monitor active rooms, force-end incidents, toggle Text-only TTS kill-switch, manage system banner, and inspect immutable audit logs.",
    "operations.loadError": "Unable to load live operations data.",
    "operations.saveSuccess": "Operations configuration updated successfully.",
    "operations.tabs.liveRooms": "Live Rooms",
    "operations.tabs.systemOps": "AI Kill-switch, Banner & Workers",
    "operations.tabs.auditLogs": "Audit Logs",
    "operations.live.searchPlaceholder": "Search room code, title, or host email...",
    "operations.live.searchButton": "Search",
    "operations.live.empty": "No rooms are currently active.",
    "operations.live.forceEnd": "Force End",
    "operations.live.forceEndTitle": "Confirm Emergency Room Force End",
    "operations.live.forceEndSuccess": "Room force-ended and recorded in audit log.",
    "operations.live.table.room": "Room",
    "operations.live.table.host": "Host",
    "operations.live.table.languages": "Languages & TTS",
    "operations.live.table.listeners": "Listeners",
    "operations.live.table.duration": "Duration",
    "operations.live.table.actions": "Actions",
    "operations.workers.title": "Background Workers & Redis Health",
    "operations.workers.failedExports": "Failed S3 Exports",
    "operations.workers.pendingJournals": "Pending Billing Journals",
    "operations.workers.inflightJournals": "In-flight Journals",
    "operations.workers.activeRooms": "Active Rooms",
    "operations.workers.redisDegraded": "Redis degraded — journal counts may be unavailable",
    "operations.killswitch.title": "AI Provider Kill-switch (Text-only Fallback)",
    "operations.killswitch.textOnlyGlobal": "Enable global Text-only mode (disable all TTS)",
    "operations.killswitch.providersLabel": "Disable TTS by Provider",
    "operations.killswitch.languagesLabel": "Disable TTS by Language",
    "operations.killswitch.saveButton": "Save Kill-switch",
    "operations.banner.title": "Platform Maintenance / Incident Banner",
    "operations.banner.enabledLabel": "Enable Public Banner",
    "operations.banner.severityLabel": "Severity",
    "operations.banner.messageViLabel": "Vietnamese Message",
    "operations.banner.messageEnLabel": "English Message",
    "operations.banner.expiresAtLabel": "Auto-hide at (optional)",
    "operations.banner.saveButton": "Save System Banner",
    "operations.audit.searchPlaceholder": "Search action, target, email, or reason...",
    "operations.audit.actionPlaceholder": "Filter action (e.g. ROOM_FORCE_END)",
    "operations.audit.exportCsv": "Export Audit CSV",
    "operations.audit.exportError": "Unable to export audit logs CSV.",
    "operations.audit.empty": "No audit logs match the current filters.",
    "operations.audit.inspectDiff": "View Diff",
    "operations.audit.pagination": "Page {page} of {totalPages} ({total} logs)",
    "operations.audit.table.time": "Time",
    "operations.audit.table.admin": "Admin",
    "operations.audit.table.action": "Action",
    "operations.audit.table.target": "Target",
    "operations.audit.table.reason": "Reason",
    "operations.audit.table.actions": "Details",
    "operations.diffModal.title": "Audit Log Diff Details",
    "operations.diffModal.beforeLabel": "Before State",
    "operations.diffModal.afterLabel": "After State",
    "operations.diffModal.emptyJson": "None",
  },
};
