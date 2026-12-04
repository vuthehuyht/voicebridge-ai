import type { LocaleMessages } from "../types";

export type MarketingMessageKey =
  // Product page shell
  | "shell.dashboard"
  | "shell.ctaTitle"
  | "shell.ctaSubtitle"
  | "shell.ctaButton"
  // Home page (/)
  | "home.nav.login"
  | "home.nav.tryFree"
  | "home.hero.badge"
  | "home.hero.titlePrefix"
  | "home.hero.titleHighlight"
  | "home.hero.subtitle"
  | "home.hero.ctaPrimary"
  | "home.hero.ctaPricing"
  | "home.hero.statLatencyValue"
  | "home.hero.statLatencyLabel"
  | "home.hero.statListenersValue"
  | "home.hero.statListenersLabel"
  | "home.hero.statLangsValue"
  | "home.hero.statLangsLabel"
  | "home.preview.liveTitle"
  | "home.preview.listeners"
  | "home.preview.burnRate"
  | "home.preview.speakerLabel"
  | "home.preview.vadStatus"
  | "home.preview.viLang"
  | "home.preview.viSample"
  | "home.preview.jaLang"
  | "home.preview.footerNote"
  | "home.preview.demoLink"
  | "home.capabilities.eyebrow"
  | "home.capabilities.title"
  | "home.capabilities.learnMore"
  | "home.cap.realtime.badge"
  | "home.cap.realtime.title"
  | "home.cap.realtime.desc"
  | "home.cap.pricing.badge"
  | "home.cap.pricing.title"
  | "home.cap.pricing.desc"
  | "home.cap.transcripts.badge"
  | "home.cap.transcripts.title"
  | "home.cap.transcripts.desc"
  | "home.cap.vocabularies.badge"
  | "home.cap.vocabularies.title"
  | "home.cap.vocabularies.desc"
  | "home.howItWorks.eyebrow"
  | "home.howItWorks.title"
  | "home.step1.title"
  | "home.step1.desc"
  | "home.step2.title"
  | "home.step2.desc"
  | "home.step3.title"
  | "home.step3.desc"
  | "home.pricing.eyebrow"
  | "home.pricing.title"
  | "home.pricing.fullLink"
  | "home.pricing.popular"
  | "home.plan.free.price"
  | "home.plan.free.credits"
  | "home.plan.free.note"
  | "home.plan.pro.price"
  | "home.plan.pro.credits"
  | "home.plan.pro.note"
  | "home.plan.business.price"
  | "home.plan.business.credits"
  | "home.plan.business.note"
  | "home.plan.enterprise.price"
  | "home.plan.enterprise.credits"
  | "home.plan.enterprise.note"
  | "home.cta.badge"
  | "home.cta.title"
  | "home.cta.subtitle"
  | "home.cta.register"
  | "home.cta.dashboard"
  // Realtime translation product page
  | "realtime.badge"
  | "realtime.title"
  | "realtime.subtitle"
  | "realtime.metric1.label"
  | "realtime.metric1.desc"
  | "realtime.metric2.label"
  | "realtime.metric2.desc"
  | "realtime.metric3.label"
  | "realtime.metric3.desc"
  | "realtime.mode.broadcast"
  | "realtime.mode.oneOnOne"
  | "realtime.tts.on"
  | "realtime.tts.off"
  | "realtime.vadBanner"
  | "realtime.ttsProvider"
  | "realtime.ttsOffNote"
  | "realtime.segmentStatus"
  | "realtime.lang.viLabel"
  | "realtime.seg.oneOnOne.hostSpeaker"
  | "realtime.seg.oneOnOne.hostSource"
  | "realtime.seg.oneOnOne.hostVi"
  | "realtime.seg.oneOnOne.guestVi"
  | "realtime.seg.broadcast.1.vi"
  | "realtime.seg.broadcast.2.vi"
  // Transcripts & AI summary product page
  | "transcripts.badge"
  | "transcripts.title"
  | "transcripts.subtitle"
  | "transcripts.fmt.txt.desc"
  | "transcripts.fmt.srt.desc"
  | "transcripts.fmt.csv.desc"
  | "transcripts.tab.summary"
  | "transcripts.tab.transcript"
  | "transcripts.cacheBadge"
  | "transcripts.summary.overviewLabel"
  | "transcripts.summary.overviewBody"
  | "transcripts.summary.takeawaysLabel"
  | "transcripts.summary.jumpButton"
  | "transcripts.summary.actionItemsLabel"
  | "transcripts.summary.actionItem1"
  | "transcripts.takeaway1.topic"
  | "transcripts.takeaway1.detail"
  | "transcripts.takeaway2.topic"
  | "transcripts.takeaway2.detail"
  | "transcripts.takeaway3.topic"
  | "transcripts.takeaway3.detail"
  | "transcripts.line1.vi"
  | "transcripts.line2.vi"
  | "transcripts.line3.vi"
  // Custom vocabularies product page
  | "vocab.badge"
  | "vocab.title"
  | "vocab.subtitle"
  | "vocab.tier.pro.quota"
  | "vocab.tier.pro.note"
  | "vocab.tier.business.quota"
  | "vocab.tier.business.note"
  | "vocab.tier.enterprise.quota"
  | "vocab.tier.enterprise.note"
  | "vocab.syncStatus"
  | "vocab.termsLabel"
  | "vocab.beforeLabel"
  | "vocab.afterLabel"
  | "vocab.uploadPrefix"
  | "vocab.uploadSuffix"
  | "vocab.domain.cloud.name"
  | "vocab.domain.cloud.before"
  | "vocab.domain.cloud.after"
  | "vocab.domain.medical.name"
  | "vocab.domain.medical.before"
  | "vocab.domain.medical.after"
  | "vocab.domain.finance.name"
  | "vocab.domain.finance.before"
  | "vocab.domain.finance.after"
  // Pricing & credits product page
  | "pricing.badge"
  | "pricing.title"
  | "pricing.subtitle"
  | "pricing.popular"
  | "pricing.bonusPrefix"
  | "pricing.priceMonthly"
  | "pricing.creditsMonthly"
  | "pricing.creditsTrial"
  | "pricing.plan.free.feat1"
  | "pricing.plan.free.feat2"
  | "pricing.plan.free.feat3"
  | "pricing.plan.free.feat4"
  | "pricing.plan.pro.feat1"
  | "pricing.plan.pro.feat2"
  | "pricing.plan.pro.feat3"
  | "pricing.plan.pro.feat4"
  | "pricing.plan.business.feat1"
  | "pricing.plan.business.feat2"
  | "pricing.plan.business.feat3"
  | "pricing.plan.business.feat4"
  | "pricing.plan.enterprise.feat1"
  | "pricing.plan.enterprise.feat2"
  | "pricing.plan.enterprise.feat3"
  | "pricing.plan.enterprise.feat4"
  | "pricing.sim.title"
  | "pricing.sim.subtitle"
  | "pricing.sim.targetLangsLabel"
  | "pricing.sim.targetLangsValue"
  | "pricing.sim.listenersLabel"
  | "pricing.sim.listenersValue"
  | "pricing.sim.ttsLabel"
  | "pricing.sim.burnRateLabel"
  | "pricing.sim.burnRateValue"
  | "pricing.sim.durationLabel"
  | "pricing.sim.durationValue"
  | "pricing.topup.title"
  | "pricing.topup.subtitle"
  | "pricing.topup.baseCredits"
  | "pricing.matrix.title"
  | "pricing.matrix.subtitle"
  | "pricing.matrix.featureHeader"
  | "pricing.matrix.supportedAria"
  | "pricing.matrix.unsupportedAria"
  | "pricing.matrix.group.rooms"
  | "pricing.matrix.row.roomMode"
  | "pricing.matrix.val.modeBroadcast"
  | "pricing.matrix.row.targetLangs"
  | "pricing.matrix.row.maxListeners"
  | "pricing.matrix.row.concurrentRooms"
  | "pricing.matrix.val.freeConcurrent"
  | "pricing.matrix.row.passcodeSchedule"
  | "pricing.matrix.row.coHosts"
  | "pricing.matrix.row.branding"
  | "pricing.matrix.val.customBranding"
  | "pricing.matrix.group.ai"
  | "pricing.matrix.row.neuralTts"
  | "pricing.matrix.row.voiceGender"
  | "pricing.matrix.row.profanity"
  | "pricing.matrix.row.vocabularies"
  | "pricing.matrix.val.vocabPro"
  | "pricing.matrix.val.vocabBusiness"
  | "pricing.matrix.val.vocabEnterprise"
  | "pricing.matrix.group.transcripts"
  | "pricing.matrix.row.retention"
  | "pricing.matrix.val.days"
  | "pricing.matrix.row.exportFormats"
  | "pricing.matrix.val.onlineOnly"
  | "pricing.matrix.val.fullFormats"
  | "pricing.matrix.row.listenerDownload"
  | "pricing.matrix.row.aiSummary"
  | "pricing.matrix.val.summarySource"
  | "pricing.matrix.val.summaryMulti"
  | "pricing.matrix.row.analytics"
  | "pricing.matrix.val.analyticsBasic"
  | "pricing.matrix.val.analyticsCsv"
  | "pricing.matrix.val.analyticsPdf"
  | "pricing.matrix.group.billing"
  | "pricing.matrix.row.softDegrade"
  | "pricing.matrix.row.autoTopup"
  | "pricing.matrix.row.vatInvoice"
  | "pricing.faq.title"
  | "pricing.faq.q1"
  | "pricing.faq.a1"
  | "pricing.faq.q2"
  | "pricing.faq.a2"
  | "pricing.faq.q3"
  | "pricing.faq.a3"
  | "pricing.faq.q4"
  | "pricing.faq.a4"
  // Help center
  | "help.nav.terms"
  | "help.nav.privacy"
  | "help.nav.back"
  | "help.badge"
  | "help.title"
  | "help.subtitle"
  | "help.supportTitle"
  | "help.faq.searchPlaceholder"
  | "help.faq.empty"
  | "help.faq.cat.account.title"
  | "help.faq.cat.account.q1"
  | "help.faq.cat.account.a1"
  | "help.faq.cat.account.q2"
  | "help.faq.cat.account.a2"
  | "help.faq.cat.account.q3"
  | "help.faq.cat.account.a3"
  | "help.faq.cat.rooms.title"
  | "help.faq.cat.rooms.q1"
  | "help.faq.cat.rooms.a1"
  | "help.faq.cat.rooms.q2"
  | "help.faq.cat.rooms.a2"
  | "help.faq.cat.rooms.q3"
  | "help.faq.cat.rooms.a3"
  | "help.faq.cat.billing.title"
  | "help.faq.cat.billing.q1"
  | "help.faq.cat.billing.a1"
  | "help.faq.cat.billing.q2"
  | "help.faq.cat.billing.a2"
  | "help.faq.cat.billing.q3"
  | "help.faq.cat.billing.a3"
  | "help.faq.cat.billing.q4"
  | "help.faq.cat.billing.a4"
  | "help.faq.cat.roles.title"
  | "help.faq.cat.roles.q1"
  | "help.faq.cat.roles.a1"
  | "help.faq.cat.roles.q2"
  | "help.faq.cat.roles.a2"
  | "help.faq.cat.transcripts.title"
  | "help.faq.cat.transcripts.q1"
  | "help.faq.cat.transcripts.a1"
  | "help.faq.cat.transcripts.q2"
  | "help.faq.cat.transcripts.a2"
  | "help.faq.cat.transcripts.q3"
  | "help.faq.cat.transcripts.a3"
  | "help.faq.cat.security.title"
  | "help.faq.cat.security.q1"
  | "help.faq.cat.security.a1"
  | "help.faq.cat.security.q2"
  | "help.faq.cat.security.a2"
  | "help.faq.cat.security.q3"
  | "help.faq.cat.security.a3"
  // Privacy page
  | "privacy.badge"
  | "privacy.updatedAt"
  | "privacy.title"
  | "privacy.subtitle"
  | "privacy.contactTitle"
  | "privacy.s1.title"
  | "privacy.s1.p1"
  | "privacy.s1.p2"
  | "privacy.s1.p3"
  | "privacy.s2.title"
  | "privacy.s2.p1"
  | "privacy.s2.p2"
  | "privacy.s3.title"
  | "privacy.s3.p1"
  | "privacy.s3.p2"
  | "privacy.s3.p3"
  | "privacy.s4.title"
  | "privacy.s4.p1"
  | "privacy.s4.p2"
  | "privacy.s5.title"
  | "privacy.s5.p1"
  | "privacy.s5.p2"
  // Terms page
  | "terms.badge"
  | "terms.updatedAt"
  | "terms.title"
  | "terms.subtitle"
  | "terms.contactTitle"
  | "terms.s1.title"
  | "terms.s1.p1"
  | "terms.s1.p2"
  | "terms.s1.p3"
  | "terms.s2.title"
  | "terms.s2.p1"
  | "terms.s2.p2"
  | "terms.s2.p3"
  | "terms.s3.title"
  | "terms.s3.p1"
  | "terms.s3.p2"
  | "terms.s3.p3"
  | "terms.s4.title"
  | "terms.s4.p1"
  | "terms.s4.p2"
  | "terms.s5.title"
  | "terms.s5.p1"
  | "terms.s5.p2";

export const marketingMessages: LocaleMessages<MarketingMessageKey> = {
  vi: {
    "shell.dashboard": "Dashboard",
    "shell.ctaTitle": "Trải nghiệm ngay với 200 Credits miễn phí",
    "shell.ctaSubtitle":
      "Khởi tạo phòng dịch 1-on-1 hoặc Broadcast trong chưa đầy 30 giây, tính cước minh bạch theo từng giây thực tế.",
    "shell.ctaButton": "Dùng thử miễn phí",

    "home.nav.login": "Đăng nhập",
    "home.nav.tryFree": "Dùng thử miễn phí",
    "home.hero.badge": "AWS ap-southeast-1 · Độ trễ phụ đề < 500ms",
    "home.hero.titlePrefix": "Dịch giọng nói thời gian thực cho mọi",
    "home.hero.titleHighlight": "cuộc họp & hội thảo toàn cầu",
    "home.hero.subtitle":
      "Phát biểu bằng ngôn ngữ mẹ đẻ và truyền tải đồng thời phụ đề cùng giọng đọc AI tự nhiên sang tối đa 10 ngôn ngữ cho 1.000 người nghe. Tối ưu chi phí với VAD lọc khoảng lặng và tính cước chính xác theo từng giây.",
    "home.hero.ctaPrimary": "Bắt đầu miễn phí · Tặng 200 Cr",
    "home.hero.ctaPricing": "Xem bảng giá",
    "home.hero.statLatencyValue": "< 500ms",
    "home.hero.statLatencyLabel": "Độ trễ phụ đề Partial",
    "home.hero.statListenersValue": "1.000",
    "home.hero.statListenersLabel": "Người nghe / phòng",
    "home.hero.statLangsValue": "10 ngôn ngữ",
    "home.hero.statLangsLabel": "Dịch song song tức thì",
    "home.preview.liveTitle": "LIVE · APAC Tech Summit 2026",
    "home.preview.listeners": "342 người nghe",
    "home.preview.burnRate": "14.2 Cr / phút",
    "home.preview.speakerLabel": "Speaker (EN-US)",
    "home.preview.vadStatus": "VAD Active · 00:18:40",
    "home.preview.viLang": "Tiếng Việt (VI)",
    "home.preview.viSample":
      "Bộ đệm vòng Redis Single-AZ đảm bảo không mất từ nào kể cả khi cập nhật hệ thống.",
    "home.preview.jaLang": "日本語 (JA)",
    "home.preview.footerNote": "Demand-Driven TTS · 0 Cr cho ngôn ngữ không bật loa",
    "home.preview.demoLink": "Xem bản demo →",
    "home.capabilities.eyebrow": "Tính năng cốt lõi",
    "home.capabilities.title":
      "Thiết kế trọn gói từ phòng họp 1-on-1 đến hội thảo nghìn người",
    "home.capabilities.learnMore": "Tìm hiểu thêm",
    "home.cap.realtime.badge": "Phiên dịch trực tiếp",
    "home.cap.realtime.title": "Hội thoại 1-on-1 & hội thảo 1.000 người",
    "home.cap.realtime.desc":
      "Dịch song song 10 ngôn ngữ với Amazon Transcribe, Translate, Polly Neural và giọng tiếng Việt Azure Neural.",
    "home.cap.pricing.badge": "Bảng giá & gói cước",
    "home.cap.pricing.title": "4 gói cố định, trừ Credit theo từng giây",
    "home.cap.pricing.desc":
      "Quy đổi minh bạch 1 USD = 100 Credits, trừ theo thứ tự Promo -> Gói tháng -> Top-up không hết hạn.",
    "home.cap.transcripts.badge": "Biên bản & tóm tắt AI",
    "home.cap.transcripts.title": "Xuất phụ đề đa định dạng & tóm tắt thông minh",
    "home.cap.transcripts.desc":
      "Tự động đóng gói .TXT, .SRT, .VTT, .CSV lên S3 và tạo bản tóm tắt đa ngôn ngữ kèm mốc thời gian.",
    "home.cap.vocabularies.badge": "Từ điển thuật ngữ",
    "home.cap.vocabularies.title": "Chuẩn hóa tên thương hiệu & từ chuyên ngành",
    "home.cap.vocabularies.desc":
      "Đồng bộ danh sách thuật ngữ kỹ thuật, y khoa, tài chính trực tiếp sang Transcribe & Translate.",
    "home.howItWorks.eyebrow": "Quy trình 3 bước",
    "home.howItWorks.title": "Lên sóng hội thảo đa ngôn ngữ chỉ trong 30 giây",
    "home.step1.title": "Tạo phòng & Mic Check (0 Cr)",
    "home.step1.desc":
      "Chọn chế độ 1-on-1 hoặc Broadcast, ngôn ngữ nguồn/đích và kiểm tra sóng âm micro trước khi bấm bắt đầu.",
    "home.step2.title": "Chiếu mã QR cho người nghe",
    "home.step2.desc":
      "Thính giả quét QR bằng điện thoại, không cần đăng nhập, tự chọn ngôn ngữ phụ đề và bật/tắt giọng đọc AI.",
    "home.step3.title": "Dịch trực tiếp & tóm tắt AI",
    "home.step3.desc":
      "Phụ đề chạy mượt < 500ms; kết thúc phòng tự động xuất biên bản S3 và tạo bản tóm tắt AI đa ngôn ngữ.",
    "home.pricing.eyebrow": "Bảng giá cố định & ví Credit",
    "home.pricing.title": "Chọn gói phù hợp, nạp thêm không lo hết hạn",
    "home.pricing.fullLink": "Xem bảng so sánh đầy đủ & ước tính chi phí",
    "home.pricing.popular": "Phổ biến",
    "home.plan.free.price": "$0",
    "home.plan.free.credits": "200 Cr dùng thử",
    "home.plan.free.note": "1-on-1 · 1 ngôn ngữ · 2 người",
    "home.plan.pro.price": "$19/th",
    "home.plan.pro.credits": "1.800 Cr/tháng",
    "home.plan.pro.note": "Broadcast · 3 ngôn ngữ · 100 người",
    "home.plan.business.price": "$59/th",
    "home.plan.business.credits": "6.000 Cr/tháng",
    "home.plan.business.note": "6 ngôn ngữ · 300 người · Auto Top-up",
    "home.plan.enterprise.price": "$199/th",
    "home.plan.enterprise.credits": "21.000 Cr/tháng",
    "home.plan.enterprise.note": "10 ngôn ngữ · 1.000 người · White-label",
    "home.cta.badge": "Sẵn sàng cho sự kiện đa ngôn ngữ tiếp theo",
    "home.cta.title": "Nhận ngay 200 Credits miễn phí khi tạo tài khoản Host",
    "home.cta.subtitle":
      "Không yêu cầu thẻ tín dụng. Hỗ trợ thanh toán Stripe & VietQR nội địa.",
    "home.cta.register": "Đăng ký miễn phí",
    "home.cta.dashboard": "Vào Dashboard",

    "realtime.badge": "Phiên dịch trực tiếp",
    "realtime.title": "Phiên dịch hội thoại 1-on-1 & hội thảo đa ngôn ngữ",
    "realtime.subtitle":
      "Chuyển đổi mượt mà giữa đàm thoại song công 2 chiều (1-on-1) và phát sóng hội trường lên đến 1.000 người nghe đồng thời với độ trễ phụ đề dưới 500ms.",
    "realtime.metric1.label": "Phụ đề tạm thời (Partial)",
    "realtime.metric1.desc": "Chạy chữ trực tiếp theo nhịp nói",
    "realtime.metric2.label": "Dịch song song 10 ngôn ngữ",
    "realtime.metric2.desc": "Amazon Translate asyncio.gather",
    "realtime.metric3.label": "Giọng đọc Neural TTS",
    "realtime.metric3.desc": "Polly Neural + Azure Speech (vi-VN)",
    "realtime.mode.broadcast": "Broadcast (1-to-1.000)",
    "realtime.mode.oneOnOne": "1-on-1 song công",
    "realtime.tts.on": "Loa TTS: BẬT",
    "realtime.tts.off": "Chỉ phụ đề (0 Cr TTS)",
    "realtime.vadBanner": "Silero VAD đang hoạt động · Tự động lọc khoảng lặng",
    "realtime.ttsProvider": "Kênh âm thanh: {provider}",
    "realtime.ttsOffNote":
      "Demand-Driven TTS tắt -> Tiết kiệm 100% chi phí giọng đọc",
    "realtime.segmentStatus": "[{time}] · Final",
    "realtime.lang.viLabel": "Tiếng Việt (VI)",
    "realtime.seg.oneOnOne.hostSpeaker": "Host (Tiếng Việt)",
    "realtime.seg.oneOnOne.hostSource":
      "Chào anh Tanaka, chúng ta cùng chốt tiến độ giao hàng quý 4 nhé.",
    "realtime.seg.oneOnOne.hostVi":
      "Chào anh Tanaka, chúng ta cùng chốt tiến độ giao hàng quý 4 nhé.",
    "realtime.seg.oneOnOne.guestVi":
      "Tôi đã rõ. Chúng tôi sẽ gửi tài liệu đặc tả cuối cùng trước thứ Ba tuần tới.",
    "realtime.seg.broadcast.1.vi":
      "Chào mừng mọi người đến với Hội nghị Kiến trúc Đám mây APAC 2026.",
    "realtime.seg.broadcast.2.vi":
      "Bộ đệm vòng Redis Single-AZ đảm bảo không mất từ nào khi chuyển đổi dự phòng.",

    "transcripts.badge": "Biên bản & tóm tắt AI",
    "transcripts.title": "Biên bản đa định dạng & tóm tắt cuộc họp bằng AI",
    "transcripts.subtitle":
      "Tự động đóng gói toàn bộ phiên dịch lên Amazon S3 (lưu 7/30/90/365 ngày theo gói) và tạo bản tóm tắt đa ngôn ngữ bằng Amazon Bedrock với cơ chế cache 0 Cr cho mọi lần xem lại.",
    "transcripts.fmt.txt.desc": "Biên bản họp đơn ngữ & song ngữ",
    "transcripts.fmt.srt.desc": "Phụ đề video chuẩn mili-giây",
    "transcripts.fmt.csv.desc": "Bảng đối chiếu đa ngôn ngữ (UTF-8 BOM)",
    "transcripts.tab.summary": "Tóm tắt AI (Amazon Bedrock)",
    "transcripts.tab.transcript": "Toàn bộ biên bản",
    "transcripts.cacheBadge": "Tạo 1 lần (15–25 Cr) · Xem lại 0 Cr từ S3 Cache",
    "transcripts.summary.overviewLabel": "Tổng quan cốt lõi (Executive Overview)",
    "transcripts.summary.overviewBody":
      "Phiên họp chốt kiến trúc ví Credit 3 ngăn trên PostgreSQL 16, tích hợp Azure AI Speech Singapore cho giọng tiếng Việt Neural và kế hoạch kiểm thử tải 1.000 người nghe cho gói Enterprise.",
    "transcripts.summary.takeawaysLabel":
      "Các luận điểm chính (bấm mốc thời gian để nhảy tới câu gốc)",
    "transcripts.summary.jumpButton": "[{time}] Xem câu gốc",
    "transcripts.summary.actionItemsLabel": "Việc cần làm (Action Items)",
    "transcripts.summary.actionItem1":
      "Hoàn thiện checklist triển khai Enterprise và chạy load test 1.000 listeners.",
    "transcripts.takeaway1.topic": "Toàn vẹn tài chính với ví Credit 3 ngăn",
    "transcripts.takeaway1.detail":
      "Trừ nguyên tử theo thứ tự Promo -> Plan -> Top-up trên PostgreSQL 16.",
    "transcripts.takeaway2.topic": "Multi-Provider TTS hỗ trợ tiếng Việt",
    "transcripts.takeaway2.detail":
      "Kết hợp Amazon Polly Neural và Azure AI Speech (southeastasia) cho vi-VN.",
    "transcripts.takeaway3.topic": "Kế hoạch kiểm thử tải 1.000 người nghe",
    "transcripts.takeaway3.detail":
      "Xác nhận độ trễ fan-out AppSync Events < 50ms trước khi mở bán Enterprise.",
    "transcripts.line1.vi":
      "Chúng tôi áp dụng transaction ACID trên PostgreSQL 16 cho ví Credit 3 ngăn.",
    "transcripts.line2.vi":
      "Azure AI Speech tại Singapore xử lý giọng đọc tiếng Việt Neural với độ trễ mạng dưới 5ms.",
    "transcripts.line3.vi":
      "Hãy chốt checklist triển khai Enterprise và kiểm thử tải 1.000 người nghe vào tuần tới.",

    "vocab.badge": "Từ điển thuật ngữ",
    "vocab.title": "Chuẩn hóa tên thương hiệu & thuật ngữ chuyên ngành",
    "vocab.subtitle":
      "Nâng cao độ chính xác nhận diện tên thương hiệu, thuật ngữ kỹ thuật, y khoa, tài chính và giữ nguyên bản dịch chuẩn cho toàn bộ sự kiện.",
    "vocab.tier.pro.quota": "2 bộ từ điển · 50 từ/bộ",
    "vocab.tier.pro.note": "Phù hợp nhóm dự án nhỏ",
    "vocab.tier.business.quota": "10 bộ từ điển · 256 từ/bộ",
    "vocab.tier.business.note": "Hội thảo & doanh nghiệp",
    "vocab.tier.enterprise.quota": "Không giới hạn + Import CSV",
    "vocab.tier.enterprise.note": "Đồng bộ tự động AWS",
    "vocab.syncStatus": "AWS Sync Status: READY",
    "vocab.termsLabel": "Từ khóa trong bộ \"{name}\":",
    "vocab.beforeLabel": "Trước khi gắn từ điển (STT mặc định)",
    "vocab.afterLabel": "Sau khi đồng bộ Custom Vocabulary",
    "vocab.uploadPrefix": "Hỗ trợ tải lên file",
    "vocab.uploadSuffix":
      "(tối đa 256 thuật ngữ/bộ) và chọn nhanh ngay khi khởi tạo phòng dịch.",
    "vocab.domain.cloud.name": "Công nghệ Cloud & AWS",
    "vocab.domain.cloud.before":
      "Hệ thống dùng Elastic Cash và App Sink trên pha ghết để truyền âm thanh qua Voice Brick.",
    "vocab.domain.cloud.after":
      "Hệ thống dùng ElastiCache và AppSync Events trên Fargate để truyền âm thanh qua VoiceBridge AI.",
    "vocab.domain.medical.name": "Y khoa & dược phẩm",
    "vocab.domain.medical.before":
      "Bệnh nhân cần đo chỉ số hát bê a một xê và làm siêu âm tim ê cô trước khi dùng mét pho min.",
    "vocab.domain.medical.after":
      "Bệnh nhân cần đo chỉ số HbA1c và làm siêu âm tim Echocardiography trước khi dùng Metformin.",
    "vocab.domain.finance.name": "Tài chính & ngân hàng",
    "vocab.domain.finance.before":
      "Cổng thanh toán tuân thủ pi xi ai đi ét ét và sinh mã việc quy rờ theo chuẩn na phát.",
    "vocab.domain.finance.after":
      "Cổng thanh toán tuân thủ PCI-DSS và sinh mã VietQR theo chuẩn NAPAS EMVCo.",

    "pricing.badge": "Bảng giá & gói cước",
    "pricing.title": "Bảng giá minh bạch, tính cước chính xác theo từng giây",
    "pricing.subtitle":
      "Quy đổi đơn giản 1 USD = 100 Credits. Luôn ưu tiên trừ Credit sắp hết hạn trước (Khuyến mãi -> Gói tháng -> Nạp thêm không hết hạn) và chỉ tính đúng thời lượng sử dụng thực tế.",
    "pricing.popular": "Phổ biến",
    "pricing.bonusPrefix": "Bonus nạp lẻ: {bonus}",
    "pricing.priceMonthly": "${price}/tháng",
    "pricing.creditsMonthly": "{credits} / tháng",
    "pricing.creditsTrial": "200 Cr dùng thử (1 lần)",
    "pricing.plan.free.feat1": "Chế độ 1-on-1 (1 ngôn ngữ, 2 người)",
    "pricing.plan.free.feat2": "Phụ đề realtime (Text-only)",
    "pricing.plan.free.feat3": "Lưu biên bản online 7 ngày",
    "pricing.plan.free.feat4": "Giới hạn 15 phút/phòng",
    "pricing.plan.pro.feat1": "1-on-1 & Broadcast (3 ngôn ngữ, 100 người)",
    "pricing.plan.pro.feat2": "Giọng đọc Neural TTS + lọc từ nhạy cảm",
    "pricing.plan.pro.feat3": "Passcode + lên lịch phòng trước",
    "pricing.plan.pro.feat4": "Export .txt/.md (30 ngày) + AI Summary gốc",
    "pricing.plan.business.feat1":
      "Broadcast 6 ngôn ngữ, 300 người, 3 phòng song song",
    "pricing.plan.business.feat2": "Chọn giọng Nam/Nữ + 3 Co-Host + Custom Logo",
    "pricing.plan.business.feat3": "Export full .txt/.srt/.vtt/.csv (90 ngày)",
    "pricing.plan.business.feat4": "AI Summary đa ngôn ngữ + Auto Top-up + VAT",
    "pricing.plan.enterprise.feat1":
      "Broadcast 10 ngôn ngữ, 1.000 người, 10 phòng song song",
    "pricing.plan.enterprise.feat2": "Full White-label + 10 Co-Host Speakers",
    "pricing.plan.enterprise.feat3": "Từ điển không giới hạn + Import CSV",
    "pricing.plan.enterprise.feat4": "Lưu biên bản 365 ngày + Analytics PDF",
    "pricing.sim.title": "Bộ mô phỏng tốc độ tiêu thụ Credit (Burn Rate)",
    "pricing.sim.subtitle":
      "Điều chỉnh cấu hình phòng để ước tính số Credit tiêu thụ mỗi phút (tính chính xác theo từng giây thực tế).",
    "pricing.sim.targetLangsLabel": "Số ngôn ngữ đích đồng thời",
    "pricing.sim.targetLangsValue": "{count} ngôn ngữ",
    "pricing.sim.listenersLabel": "Số người nghe trực tuyến",
    "pricing.sim.listenersValue": "{count} người",
    "pricing.sim.ttsLabel": "Bật giọng đọc Neural TTS (Polly + Azure vi-VN)",
    "pricing.sim.burnRateLabel": "Ước tính Burn Rate",
    "pricing.sim.burnRateValue": "{rate} Cr / phút",
    "pricing.sim.durationLabel": "Thời lượng với gói {name} ({credits})",
    "pricing.sim.durationValue": "~{minutes} phút",
    "pricing.topup.title": "3 gói Top-up lẻ cố định (không hết hạn)",
    "pricing.topup.subtitle":
      "Mua thêm bất cứ lúc nào qua Stripe hoặc VietQR, tự động cộng thêm % Bonus theo gói Subscription hiện tại.",
    "pricing.topup.baseCredits": "{credits} gốc",
    "pricing.matrix.title": "So sánh chi tiết tính năng giữa {count} gói",
    "pricing.matrix.subtitle":
      "Toàn bộ giới hạn và tính năng được mở khóa tự động ngay khi nâng gói.",
    "pricing.matrix.featureHeader": "Tính năng",
    "pricing.matrix.supportedAria": "Có hỗ trợ",
    "pricing.matrix.unsupportedAria": "Không hỗ trợ",
    "pricing.matrix.group.rooms": "Phòng & điều khiển",
    "pricing.matrix.row.roomMode": "Chế độ phòng",
    "pricing.matrix.val.modeBroadcast": "1-on-1 & Broadcast",
    "pricing.matrix.row.targetLangs": "Ngôn ngữ đích đồng thời",
    "pricing.matrix.row.maxListeners": "Sĩ số người nghe tối đa",
    "pricing.matrix.row.concurrentRooms": "Số phòng chạy song song",
    "pricing.matrix.val.freeConcurrent": "1 (tối đa 15p)",
    "pricing.matrix.row.passcodeSchedule": "Mật khẩu phòng & lên lịch trước",
    "pricing.matrix.row.coHosts": "Nhiều diễn giả luân phiên (Co-Host)",
    "pricing.matrix.row.branding": "Tùy biến thương hiệu phòng nghe",
    "pricing.matrix.val.customBranding": "Custom Logo/Màu",
    "pricing.matrix.group.ai": "AI & giọng đọc",
    "pricing.matrix.row.neuralTts": "Giọng đọc Neural TTS (Polly + Azure vi-VN)",
    "pricing.matrix.row.voiceGender": "Chọn giọng đọc Nam / Nữ theo ngôn ngữ",
    "pricing.matrix.row.profanity": "Lọc từ nhạy cảm (Profanity Masking)",
    "pricing.matrix.row.vocabularies": "Bộ từ điển chuyên ngành",
    "pricing.matrix.val.vocabPro": "2 bộ (50 từ)",
    "pricing.matrix.val.vocabBusiness": "10 bộ (256 từ)",
    "pricing.matrix.val.vocabEnterprise": "Không giới hạn + CSV",
    "pricing.matrix.group.transcripts": "Biên bản & hậu kỳ",
    "pricing.matrix.row.retention": "Thời gian lưu trữ biên bản trên S3",
    "pricing.matrix.val.days": "{count} ngày",
    "pricing.matrix.row.exportFormats": "Định dạng xuất file biên bản",
    "pricing.matrix.val.onlineOnly": "Chỉ xem online",
    "pricing.matrix.val.fullFormats": "Full định dạng",
    "pricing.matrix.row.listenerDownload": "Cho phép người nghe tải biên bản",
    "pricing.matrix.row.aiSummary": "AI tóm tắt cuộc họp (Bedrock)",
    "pricing.matrix.val.summarySource": "Ngôn ngữ gốc (15 Cr)",
    "pricing.matrix.val.summaryMulti": "Đa ngôn ngữ (25 Cr)",
    "pricing.matrix.row.analytics": "Thống kê phân tích phiên (Analytics)",
    "pricing.matrix.val.analyticsBasic": "Cơ bản",
    "pricing.matrix.val.analyticsCsv": "Chi tiết + CSV",
    "pricing.matrix.val.analyticsPdf": "Chi tiết + PDF",
    "pricing.matrix.group.billing": "Thanh toán & hỗ trợ",
    "pricing.matrix.row.softDegrade": "Hạ cấp mềm tắt TTS khi còn < 1 phút",
    "pricing.matrix.row.autoTopup": "Tự động nạp gói Credit (Auto Top-up)",
    "pricing.matrix.row.vatInvoice": "Xuất hóa đơn VAT doanh nghiệp (PDF)",
    "pricing.faq.title": "Câu hỏi thường gặp về gói & ví Credit",
    "pricing.faq.q1": "Thứ tự trừ 3 ngăn Credit và hạn sử dụng hoạt động thế nào?",
    "pricing.faq.a1":
      "Hệ thống luôn ưu tiên trừ ngăn sắp hết hạn trước theo đúng thứ tự: Promo Credits (hạn dùng 30 ngày) -> Plan Credits (tặng hàng tháng, reset cuối chu kỳ) -> Top-up Credits (mua lẻ, không bao giờ hết hạn).",
    "pricing.faq.q2":
      "Nếu hủy gia hạn hoặc hạ về gói FREE, tôi có bị mất Top-up Credits hay biên bản cũ không?",
    "pricing.faq.a2":
      "Không. Toàn bộ Top-up Credits được bảo toàn 100% để bạn tiếp tục sử dụng. Biên bản các phòng đã kết thúc vẫn giữ nguyên hạn lưu trữ tại thời điểm tạo phòng và có thêm 14 ngày ân hạn để tải về.",
    "pricing.faq.q3": "Chế độ 1-on-1 song công 2 chiều tính Credit như thế nào?",
    "pricing.faq.a3":
      "Do cả hai người tham gia đều có thể nói đồng thời (2 luồng nhận diện giọng nói & dịch máy chạy song song), tổng thời lượng tiếng nói của cả 2 đầu micro được tính chính xác theo từng giây vào ví của Host.",
    "pricing.faq.q4":
      "Nếu dịch vụ AI gặp sự cố (lỗi 5xx), tôi có bị trừ Credit không?",
    "pricing.faq.a4":
      "Tuyệt đối không. Mọi khung âm thanh hoặc ký tự dịch/giọng đọc bị lỗi 5xx từ phía nhà cung cấp AI đều được loại trừ hoàn toàn khỏi bộ đếm trừ Credit (0 Cr).",

    "help.nav.terms": "Điều khoản sử dụng",
    "help.nav.privacy": "Chính sách bảo mật",
    "help.nav.back": "Quay lại",
    "help.badge": "Trung tâm trợ giúp",
    "help.title": "Trung tâm trợ giúp",
    "help.subtitle":
      "Tìm câu trả lời nhanh về tài khoản, phòng dịch, Credit, quyền Host/Listener, biên bản và bảo mật. Không tìm thấy điều bạn cần? Liên hệ đội ngũ hỗ trợ bên dưới.",
    "help.supportTitle": "Vẫn cần hỗ trợ thêm?",
    "help.faq.searchPlaceholder": "Tìm câu hỏi...",
    "help.faq.empty":
      "Không tìm thấy câu hỏi phù hợp. Hãy thử từ khóa khác hoặc liên hệ hỗ trợ bên dưới.",
    "help.faq.cat.account.title": "Tài khoản & đăng nhập",
    "help.faq.cat.account.q1": "Làm sao để đăng ký tài khoản Host?",
    "help.faq.cat.account.a1":
      "Đăng ký bằng email và mật khẩu, không cần thẻ thanh toán cho gói Free. Tài khoản được xác thực qua Amazon Cognito trước khi bạn có thể tạo phòng dịch.",
    "help.faq.cat.account.q2": "Tôi quên mật khẩu thì phải làm sao?",
    "help.faq.cat.account.a2":
      "Chọn \"Quên mật khẩu\" ở trang đăng nhập, hệ thống gửi email đặt lại mật khẩu an toàn qua Amazon Cognito. Refresh Token được lưu trong HttpOnly Cookie nên bạn có thể thu hồi phiên đăng nhập trên mọi thiết bị.",
    "help.faq.cat.account.q3":
      "Tôi muốn xóa tài khoản và toàn bộ dữ liệu cá nhân?",
    "help.faq.cat.account.a3":
      "Bạn có thể yêu cầu xóa tài khoản và dữ liệu cá nhân trong cài đặt tài khoản hoặc liên hệ email hỗ trợ, theo đúng quyền riêng tư GDPR/PDPA.",
    "help.faq.cat.rooms.title": "Phòng dịch & phiên dịch AI thời gian thực",
    "help.faq.cat.rooms.q1": "Độ trễ dịch thuật trong phòng là bao nhiêu?",
    "help.faq.cat.rooms.a1":
      "Mỗi câu nói được nhận diện, dịch và trả về dưới 500ms, kể cả khi dịch song song sang nhiều ngôn ngữ cùng lúc nhờ xử lý bất đồng bộ.",
    "help.faq.cat.rooms.q2": "Một phòng dịch hỗ trợ tối đa bao nhiêu người nghe?",
    "help.faq.cat.rooms.a2":
      "Tối đa 1.000 người nghe mỗi phòng, nhờ cơ chế fan-out qua AWS AppSync Events thay vì gửi riêng từng kết nối.",
    "help.faq.cat.rooms.q3":
      "Nếu mất kết nối giữa chừng thì phụ đề có bị mất không?",
    "help.faq.cat.rooms.a3":
      "Không. Âm thanh được đệm 10 giây trên Redis và có cơ chế chuyển giao êm (graceful handover) khi máy chủ cần khởi động lại, đảm bảo không mất câu đang nói dở.",
    "help.faq.cat.billing.title": "Credit & thanh toán",
    "help.faq.cat.billing.q1": "1 Credit tương đương bao nhiêu tiền?",
    "help.faq.cat.billing.a1":
      "1 USD = 100 Credit. Mọi tính năng trong hệ thống được quy đổi và trừ theo đơn vị Credit.",
    "help.faq.cat.billing.q2": "Ví Credit trừ theo thứ tự nào?",
    "help.faq.cat.billing.a2":
      "Ví có 3 ngăn và trừ theo thứ tự ưu tiên: Promo Credits (có hạn dùng) trước, rồi đến Plan Credits (reset cuối chu kỳ gói tháng), cuối cùng là Top-up Credits (không hết hạn).",
    "help.faq.cat.billing.q3":
      "Nếu nhà cung cấp AI bị lỗi trong lúc tôi đang dùng thì có bị trừ Credit không?",
    "help.faq.cat.billing.a3":
      "Không. Mọi khung âm thanh hoặc ký tự phát sinh lỗi 5xx từ phía nhà cung cấp AI đều được miễn phí hoàn toàn (0 Cr).",
    "help.faq.cat.billing.q4": "Tôi có thể thanh toán bằng những kênh nào?",
    "help.faq.cat.billing.a4":
      "Hệ thống hỗ trợ thanh toán qua Stripe (thẻ quốc tế) hoặc VietQR.",
    "help.faq.cat.roles.title": "Quyền Host & Listener",
    "help.faq.cat.roles.q1": "Host và Listener khác nhau như thế nào?",
    "help.faq.cat.roles.a1":
      "Host là người tạo phòng, trả phí sử dụng và điều khiển cài đặt phòng. Listener tham gia qua đường dẫn hoặc mã phòng, không bị tính phí cá nhân và chỉ nhận phụ đề/âm thanh theo cấu hình mà Host cho phép.",
    "help.faq.cat.roles.q2": "Listener có tải được biên bản cuộc họp không?",
    "help.faq.cat.roles.a2":
      "Chỉ khi Host chủ động bật tùy chọn cho phép tải xuống cho phòng đó.",
    "help.faq.cat.transcripts.title": "Biên bản & tóm tắt AI",
    "help.faq.cat.transcripts.q1": "Biên bản dịch được lưu trong bao lâu?",
    "help.faq.cat.transcripts.a1":
      "Thời hạn lưu phụ thuộc vào gói dịch vụ tại thời điểm kết thúc phòng: FREE 7 ngày, PRO 30 ngày, BUSINESS 90 ngày, ENTERPRISE 365 ngày.",
    "help.faq.cat.transcripts.q2":
      "Ai được quyền tạo tóm tắt AI cho cuộc họp?",
    "help.faq.cat.transcripts.a2":
      "Chỉ Host mới có thể bấm tạo tóm tắt AI. Nếu phòng đã có bản tóm tắt lưu sẵn, bạn xem lại hoàn toàn miễn phí; nếu chưa có, hệ thống sẽ tạo mới và trừ Credit một lần.",
    "help.faq.cat.transcripts.q3": "Biên bản xuất ra ở định dạng nào?",
    "help.faq.cat.transcripts.a3":
      "Biên bản có thể xuất dưới dạng .txt, .srt, .vtt, .csv kèm bản tóm tắt AI.",
    "help.faq.cat.security.title": "Bảo mật & quyền riêng tư",
    "help.faq.cat.security.q1":
      "Âm thanh và phụ đề truyền đi có được mã hóa không?",
    "help.faq.cat.security.a1":
      "Có. Mọi kết nối truyền tải qua HTTPS/WSS (TLS) trong toàn bộ phiên dịch.",
    "help.faq.cat.security.q2":
      "File giọng đọc AI (TTS) được lưu trong bao lâu?",
    "help.faq.cat.security.a2":
      "Tối đa 24 giờ trên Amazon S3, sau đó tự động xóa vĩnh viễn.",
    "help.faq.cat.security.q3": "Dữ liệu của tôi được xử lý ở khu vực nào?",
    "help.faq.cat.security.a3":
      "Dữ liệu được xử lý tại AWS vùng Singapore (ap-southeast-1) và Azure AI Speech vùng southeastasia cho giọng đọc tiếng Việt, Thái, Indonesia.",

    "privacy.badge": "Bảo mật & quyền riêng tư",
    "privacy.updatedAt": "Cập nhật lần cuối: 19/11/2026",
    "privacy.title": "Chính sách bảo mật",
    "privacy.subtitle":
      "VoiceBridge AI cam kết bảo vệ dữ liệu giọng nói, biên bản hội thảo và thông tin tài khoản của bạn theo các tiêu chuẩn bảo mật hiện đại.",
    "privacy.contactTitle": "Yêu cầu hỗ trợ bảo mật hoặc xóa dữ liệu cá nhân:",
    "privacy.s1.title": "1. Dữ liệu chúng tôi thu thập",
    "privacy.s1.p1":
      "Thông tin tài khoản Host: họ tên, địa chỉ email, ngôn ngữ mặc định, múi giờ và thông tin xuất hóa đơn VAT (nếu bạn chủ động cung cấp).",
    "privacy.s1.p2":
      "Dữ liệu phiên dịch: luồng âm thanh đầu vào khi bạn bật micro, văn bản nhận diện/bản dịch và thông số kỹ thuật phục vụ đối soát Credit (số giây nói, số ký tự, số lượng người nghe).",
    "privacy.s1.p3":
      "Thông tin thanh toán: chúng tôi chỉ lưu mã giao dịch và mã tham chiếu từ Stripe/VietQR, tuyệt đối không lưu số thẻ tín dụng thô (PAN) hay mã CVV trên hệ thống.",
    "privacy.s2.title": "2. Cách xử lý âm thanh & nhà cung cấp AI",
    "privacy.s2.p1":
      "Luồng âm thanh được mã hóa truyền tải qua HTTPS/WSS (TLS) và chỉ đệm tạm thời tối đa 10 giây trên Redis nội bộ vùng Singapore (AWS ap-southeast-1) nhằm đảm bảo không mất chữ khi chuyển đổi máy chủ.",
    "privacy.s2.p2":
      "Dữ liệu giọng nói và văn bản được xử lý thời gian thực qua Amazon Transcribe, Amazon Translate, Amazon Polly, Amazon Bedrock và Azure AI Speech (vùng Singapore southeastasia cho tiếng Việt) để trả kết quả dịch trực tiếp.",
    "privacy.s3.title": "3. Thời gian lưu trữ & tự động xóa dữ liệu",
    "privacy.s3.p1":
      "File âm thanh giọng đọc AI (TTS .mp3): chỉ phục vụ phát trực tiếp trong phiên và tự động xóa vĩnh viễn khỏi Amazon S3 sau 24 giờ.",
    "privacy.s3.p2":
      "Biên bản bản dịch & tóm tắt AI trên S3: được lưu theo thời hạn gói dịch vụ tại thời điểm kết thúc phòng (FREE: 7 ngày, PRO: 30 ngày, BUSINESS: 90 ngày, ENTERPRISE: 365 ngày) và tự động xóa khi hết hạn.",
    "privacy.s3.p3":
      "Listener chỉ được tải biên bản nếu Host chủ động bật tùy chọn cho phép tải xuống cho phòng đó.",
    "privacy.s4.title": "4. Bảo mật phiên đăng nhập & kiểm toán",
    "privacy.s4.p1":
      "Xác thực Host sử dụng Amazon Cognito (JWT RS256 qua JWKS). Refresh Token chỉ lưu trong HttpOnly Cookie để bảo vệ trước tấn công XSS và hỗ trợ thu hồi tức thì trên mọi thiết bị.",
    "privacy.s4.p2":
      "Mọi thao tác can thiệp quản trị hệ thống đều được ghi nhận trong nhật ký kiểm toán bất biến (Audit Logs).",
    "privacy.s5.title": "5. Quyền riêng tư & xóa dữ liệu (GDPR / PDPA)",
    "privacy.s5.p1":
      "Màn hình người nghe luôn hiển thị thông báo minh bạch rằng phiên họp đang được dịch thuật và lưu biên bản bằng AI.",
    "privacy.s5.p2":
      "Host có toàn quyền chủ động xóa biên bản của từng phòng bất kỳ lúc nào hoặc yêu cầu xóa tài khoản và dữ liệu cá nhân thông qua cài đặt tài khoản hoặc liên hệ {supportEmail}.",

    "terms.badge": "Tài liệu pháp lý",
    "terms.updatedAt": "Cập nhật lần cuối: 19/11/2026",
    "terms.title": "Điều khoản sử dụng",
    "terms.subtitle":
      "Bằng việc đăng ký tài khoản hoặc sử dụng dịch vụ dịch thuật thời gian thực VoiceBridge AI, bạn đồng ý tuân thủ các điều khoản dưới đây.",
    "terms.contactTitle":
      "Cần giải đáp thêm về điều khoản hoặc hợp đồng Enterprise?",
    "terms.s1.title": "1. Phạm vi dịch vụ & tài khoản",
    "terms.s1.p1":
      "VoiceBridge AI cung cấp nền tảng dịch thuật giọng nói và phụ đề thời gian thực (Speech-to-Speech & Speech-to-Text) cho chế độ 1-on-1 và hội thảo Broadcast đa ngôn ngữ.",
    "terms.s1.p2":
      "Chủ phòng (Host) chịu trách nhiệm bảo mật thông tin đăng nhập, nội dung phát biểu trong phòng và thông báo cho người tham gia rằng phiên đang được phiên dịch và lưu biên bản bằng AI.",
    "terms.s1.p3":
      "Người nghe (Listener) tham gia qua đường dẫn hoặc mã phòng không bị tính phí cá nhân và chỉ có quyền nhận phụ đề/âm thanh theo cấu hình của Host.",
    "terms.s2.title": "2. Gói dịch vụ, ví Credit 3 ngăn & thanh toán",
    "terms.s2.p1":
      "Đơn vị sử dụng dịch vụ là Credit (1 USD = 100 Credits). Hệ thống cung cấp 4 gói thuê bao cố định theo tháng (FREE, PRO, BUSINESS, ENTERPRISE) cùng 3 gói nạp lẻ cố định (PACK_S, PACK_M, PACK_L).",
    "terms.s2.p2":
      "Mỗi ví duy trì 3 ngăn Credit và ưu tiên khấu trừ theo thứ tự: Promo Credits (có hạn dùng) -> Plan Credits (reset cuối chu kỳ gói tháng) -> Top-up Credits (không hết hạn, bảo toàn kể cả khi hạ gói).",
    "terms.s2.p3":
      "Khi nâng gói (Upgrade), chu kỳ 30 ngày mới và toàn bộ quyền lợi gói mới được kích hoạt ngay sau khi thanh toán thành công qua Stripe hoặc VietQR. Khi hủy gia hạn, quyền lợi gói hiện tại được giữ nguyên đến hết ngày cuối chu kỳ đã thanh toán.",
    "terms.s3.title": "3. Cơ chế tính cước theo từng giây & bảo vệ chi phí",
    "terms.s3.p1":
      "Chi phí phòng dịch được đo và khấu trừ chính xác theo từng giây sử dụng thực tế (Per-Second Billing) dựa trên thời lượng tiếng nói (sau lọc khoảng lặng VAD), số ký tự dịch, số ký tự tổng hợp giọng đọc khi có người bật loa và tổng người-giây kết nối.",
    "terms.s3.p2":
      "Mọi khung âm thanh hoặc ký tự phát sinh lỗi 5xx từ phía nhà cung cấp AI sẽ không bị trừ Credit (0 Cr).",
    "terms.s3.p3":
      "Phiên dịch sẽ tự động hạ cấp mềm tắt giọng đọc (nếu được bật) khi còn dưới 1 phút Credit ước tính và đóng phiên an toàn khi số dư chạm 0 Credit.",
    "terms.s4.title": "4. Chính sách sử dụng hợp lệ & chống lạm dụng",
    "terms.s4.p1":
      "Nghiêm cấm sử dụng dịch vụ để truyền bá nội dung vi phạm pháp luật, xâm phạm bản quyền hoặc tạo hàng loạt tài khoản bằng email dùng một lần nhằm trục lợi Credit dùng thử (Welcome Bonus).",
    "terms.s4.p2":
      "VoiceBridge AI có quyền tạm khóa tài khoản hoặc đóng khẩn cấp phòng đang hoạt động nếu phát hiện hành vi gian lận thanh toán hoặc vi phạm nghiêm trọng điều khoản này.",
    "terms.s5.title": "5. Hoàn tiền & liên hệ",
    "terms.s5.p1":
      "Yêu cầu hoàn tiền đối với giao dịch lỗi kỹ thuật hoặc thanh toán nhầm được tiếp nhận trong vòng 7 ngày qua email {supportEmail} kèm mã giao dịch.",
    "terms.s5.p2":
      "Khi có thay đổi trọng yếu đối với Điều khoản sử dụng, chúng tôi sẽ thông báo trước ít nhất 14 ngày qua email đăng ký tài khoản.",
  },
  en: {
    "shell.dashboard": "Dashboard",
    "shell.ctaTitle": "Start now with 200 free Credits",
    "shell.ctaSubtitle":
      "Launch a 1-on-1 or Broadcast translation room in under 30 seconds with transparent per-second billing.",
    "shell.ctaButton": "Start free trial",

    "home.nav.login": "Sign in",
    "home.nav.tryFree": "Start free trial",
    "home.hero.badge": "AWS ap-southeast-1 · Subtitle latency < 500ms",
    "home.hero.titlePrefix": "Real-time speech translation for every",
    "home.hero.titleHighlight": "global meeting & conference",
    "home.hero.subtitle":
      "Speak in your native language and stream live subtitles plus natural AI voices into up to 10 languages for 1,000 listeners. Optimize spend with VAD silence filtering and exact per-second billing.",
    "home.hero.ctaPrimary": "Start free · Get 200 Cr",
    "home.hero.ctaPricing": "View pricing",
    "home.hero.statLatencyValue": "< 500ms",
    "home.hero.statLatencyLabel": "Partial subtitle latency",
    "home.hero.statListenersValue": "1,000",
    "home.hero.statListenersLabel": "Listeners / room",
    "home.hero.statLangsValue": "10 languages",
    "home.hero.statLangsLabel": "Instant parallel MT",
    "home.preview.liveTitle": "LIVE · APAC Tech Summit 2026",
    "home.preview.listeners": "342 listeners",
    "home.preview.burnRate": "14.2 Cr / min",
    "home.preview.speakerLabel": "Speaker (EN-US)",
    "home.preview.vadStatus": "VAD Active · 00:18:40",
    "home.preview.viLang": "Vietnamese (VI)",
    "home.preview.viSample":
      "Bộ đệm vòng Redis Single-AZ đảm bảo không mất từ nào kể cả khi cập nhật hệ thống.",
    "home.preview.jaLang": "日本語 (JA)",
    "home.preview.footerNote": "Demand-Driven TTS · 0 Cr for muted languages",
    "home.preview.demoLink": "View demo →",
    "home.capabilities.eyebrow": "Core capabilities",
    "home.capabilities.title":
      "Built end-to-end from 1-on-1 calls to 1,000-listener conferences",
    "home.capabilities.learnMore": "Learn more",
    "home.cap.realtime.badge": "Live translation",
    "home.cap.realtime.title": "1-on-1 calls & 1,000-listener broadcasts",
    "home.cap.realtime.desc":
      "Parallel translation across 10 languages powered by Amazon Transcribe, Translate, Polly Neural, and Azure Vietnamese Neural TTS.",
    "home.cap.pricing.badge": "Pricing & plans",
    "home.cap.pricing.title": "4 fixed plans with per-second Credit billing",
    "home.cap.pricing.desc":
      "Transparent 1 USD = 100 Credits conversion, deducted in order: Promo -> Monthly Plan -> Non-expiring Top-up.",
    "home.cap.transcripts.badge": "Transcripts & AI summary",
    "home.cap.transcripts.title": "Multi-format exports & smart AI summaries",
    "home.cap.transcripts.desc":
      "Automatically package .TXT, .SRT, .VTT, and .CSV to S3 and generate multilingual summaries with timestamps.",
    "home.cap.vocabularies.badge": "Custom vocabularies",
    "home.cap.vocabularies.title": "Standardize brand names & domain terms",
    "home.cap.vocabularies.desc":
      "Sync engineering, medical, and financial glossaries directly to Amazon Transcribe & Translate.",
    "home.howItWorks.eyebrow": "3-step workflow",
    "home.howItWorks.title": "Go live with multilingual events in 30 seconds",
    "home.step1.title": "Create room & Mic Check (0 Cr)",
    "home.step1.desc":
      "Choose 1-on-1 or Broadcast mode, source/target languages, and test microphone waveforms before starting.",
    "home.step2.title": "Share QR code with listeners",
    "home.step2.desc":
      "Attendees scan the QR code on mobile with no login required, pick subtitle languages, and toggle AI voice.",
    "home.step3.title": "Live translation & AI summary",
    "home.step3.desc":
      "Subtitles stream under 500ms; when the room ends, S3 transcripts and multilingual AI summaries are ready.",
    "home.pricing.eyebrow": "Fixed plans & Credit wallet",
    "home.pricing.title": "Pick the right plan, top up without expiration",
    "home.pricing.fullLink": "View full comparison matrix & cost estimator",
    "home.pricing.popular": "Popular",
    "home.plan.free.price": "$0",
    "home.plan.free.credits": "200 Cr trial",
    "home.plan.free.note": "1-on-1 · 1 language · 2 seats",
    "home.plan.pro.price": "$19/mo",
    "home.plan.pro.credits": "1,800 Cr/mo",
    "home.plan.pro.note": "Broadcast · 3 languages · 100 seats",
    "home.plan.business.price": "$59/mo",
    "home.plan.business.credits": "6,000 Cr/mo",
    "home.plan.business.note": "6 languages · 300 seats · Auto Top-up",
    "home.plan.enterprise.price": "$199/mo",
    "home.plan.enterprise.credits": "21,000 Cr/mo",
    "home.plan.enterprise.note": "10 languages · 1,000 seats · White-label",
    "home.cta.badge": "Ready for your next multilingual event",
    "home.cta.title": "Get 200 free Credits when you create a Host account",
    "home.cta.subtitle":
      "No credit card required. Supports Stripe & local VietQR payments.",
    "home.cta.register": "Sign up free",
    "home.cta.dashboard": "Open Dashboard",

    "realtime.badge": "Live translation",
    "realtime.title": "1-on-1 conversations & multilingual conference translation",
    "realtime.subtitle":
      "Switch seamlessly between full-duplex 1-on-1 calls and conference broadcasts for up to 1,000 concurrent listeners with under-500ms subtitle latency.",
    "realtime.metric1.label": "Partial subtitles",
    "realtime.metric1.desc": "Live streaming text as you speak",
    "realtime.metric2.label": "Parallel 10-language MT",
    "realtime.metric2.desc": "Amazon Translate asyncio.gather",
    "realtime.metric3.label": "Neural TTS voices",
    "realtime.metric3.desc": "Polly Neural + Azure Speech (vi-VN)",
    "realtime.mode.broadcast": "Broadcast (1-to-1,000)",
    "realtime.mode.oneOnOne": "1-on-1 full-duplex",
    "realtime.tts.on": "TTS Audio: ON",
    "realtime.tts.off": "Subtitles only (0 Cr TTS)",
    "realtime.vadBanner": "Silero VAD active · Automatic silence filtering",
    "realtime.ttsProvider": "Audio channel: {provider}",
    "realtime.ttsOffNote": "Demand-Driven TTS off -> Save 100% of TTS voice cost",
    "realtime.segmentStatus": "[{time}] · Final",
    "realtime.lang.viLabel": "Vietnamese (VI)",
    "realtime.seg.oneOnOne.hostSpeaker": "Host (Vietnamese)",
    "realtime.seg.oneOnOne.hostSource":
      "Hello Mr. Tanaka, let's finalize our Q4 delivery timeline together.",
    "realtime.seg.oneOnOne.hostVi":
      "Chào anh Tanaka, chúng ta cùng chốt tiến độ giao hàng quý 4 nhé.",
    "realtime.seg.oneOnOne.guestVi":
      "Tôi đã rõ. Chúng tôi sẽ gửi tài liệu đặc tả cuối cùng trước thứ Ba tuần tới.",
    "realtime.seg.broadcast.1.vi":
      "Chào mừng mọi người đến với Hội nghị Kiến trúc Đám mây APAC 2026.",
    "realtime.seg.broadcast.2.vi":
      "Bộ đệm vòng Redis Single-AZ đảm bảo không mất từ nào khi chuyển đổi dự phòng.",

    "transcripts.badge": "Transcripts & AI summary",
    "transcripts.title": "Multi-format transcripts & AI meeting summaries",
    "transcripts.subtitle":
      "Automatically package every session to Amazon S3 (retained 7/30/90/365 days by plan) and generate multilingual Amazon Bedrock summaries with 0 Cr cached replays.",
    "transcripts.fmt.txt.desc": "Monolingual & bilingual meeting notes",
    "transcripts.fmt.srt.desc": "Millisecond-accurate video subtitles",
    "transcripts.fmt.csv.desc": "Multilingual comparison table (UTF-8 BOM)",
    "transcripts.tab.summary": "AI Summary (Amazon Bedrock)",
    "transcripts.tab.transcript": "Full transcript",
    "transcripts.cacheBadge":
      "Generate once (15–25 Cr) · Replay 0 Cr from S3 Cache",
    "transcripts.summary.overviewLabel": "Executive Overview",
    "transcripts.summary.overviewBody":
      "The meeting finalized the 3-bucket Credit wallet architecture on PostgreSQL 16, Azure AI Speech Singapore integration for Vietnamese Neural TTS, and the 1,000-listener load test plan for Enterprise.",
    "transcripts.summary.takeawaysLabel":
      "Key takeaways (click a timestamp to jump to the source line)",
    "transcripts.summary.jumpButton": "[{time}] View source",
    "transcripts.summary.actionItemsLabel": "Action Items",
    "transcripts.summary.actionItem1":
      "Complete the Enterprise rollout checklist and run the 1,000-listener load test.",
    "transcripts.takeaway1.topic":
      "Financial integrity with the 3-bucket Credit wallet",
    "transcripts.takeaway1.detail":
      "Atomic deduction in order Promo -> Plan -> Top-up on PostgreSQL 16.",
    "transcripts.takeaway2.topic": "Multi-Provider TTS supporting Vietnamese",
    "transcripts.takeaway2.detail":
      "Combines Amazon Polly Neural and Azure AI Speech (southeastasia) for vi-VN.",
    "transcripts.takeaway3.topic": "1,000-listener load test plan",
    "transcripts.takeaway3.detail":
      "Verify AppSync Events fan-out latency < 50ms ahead of Enterprise launch.",
    "transcripts.line1.vi":
      "Chúng tôi áp dụng transaction ACID trên PostgreSQL 16 cho ví Credit 3 ngăn.",
    "transcripts.line2.vi":
      "Azure AI Speech tại Singapore xử lý giọng đọc tiếng Việt Neural với độ trễ mạng dưới 5ms.",
    "transcripts.line3.vi":
      "Hãy chốt checklist triển khai Enterprise và kiểm thử tải 1.000 người nghe vào tuần tới.",

    "vocab.badge": "Custom vocabularies",
    "vocab.title": "Standardize brand names & domain terminology",
    "vocab.subtitle":
      "Boost recognition accuracy for brand names, engineering, medical, and financial terms and preserve consistent translations across every session.",
    "vocab.tier.pro.quota": "2 vocabularies · 50 terms/set",
    "vocab.tier.pro.note": "Ideal for small project teams",
    "vocab.tier.business.quota": "10 vocabularies · 256 terms/set",
    "vocab.tier.business.note": "Conferences & enterprises",
    "vocab.tier.enterprise.quota": "Unlimited + CSV Import",
    "vocab.tier.enterprise.note": "Automatic AWS synchronization",
    "vocab.syncStatus": "AWS Sync Status: READY",
    "vocab.termsLabel": "Terms in \"{name}\":",
    "vocab.beforeLabel": "Before vocabulary (default STT)",
    "vocab.afterLabel": "After Custom Vocabulary sync",
    "vocab.uploadPrefix": "Supports uploading",
    "vocab.uploadSuffix":
      "(up to 256 terms/set) with quick selection when creating a room.",
    "vocab.domain.cloud.name": "Cloud & AWS Engineering",
    "vocab.domain.cloud.before":
      "The system uses Elastic Cash and App Sink on far gate to stream audio via Voice Brick.",
    "vocab.domain.cloud.after":
      "The system uses ElastiCache and AppSync Events on Fargate to stream audio via VoiceBridge AI.",
    "vocab.domain.medical.name": "Medical & Pharma",
    "vocab.domain.medical.before":
      "The patient needs an H B A one C test and an echo cardiogram before starting met four min.",
    "vocab.domain.medical.after":
      "The patient needs an HbA1c test and Echocardiography before starting Metformin.",
    "vocab.domain.finance.name": "Finance & Banking",
    "vocab.domain.finance.before":
      "The payment gateway complies with P C I D S S and generates Viet Q R per na pass.",
    "vocab.domain.finance.after":
      "The payment gateway complies with PCI-DSS and generates VietQR per NAPAS EMVCo.",

    "pricing.badge": "Pricing & plans",
    "pricing.title": "Transparent pricing, billed accurately per second",
    "pricing.subtitle":
      "Simple 1 USD = 100 Credits conversion. Always deducts expiring Credits first (Promo -> Monthly Plan -> Non-expiring Top-up) and bills only actual usage.",
    "pricing.popular": "Popular",
    "pricing.bonusPrefix": "Top-up bonus: {bonus}",
    "pricing.priceMonthly": "${price}/mo",
    "pricing.creditsMonthly": "{credits} / mo",
    "pricing.creditsTrial": "200 Cr trial (one-time)",
    "pricing.plan.free.feat1": "1-on-1 mode (1 language, 2 seats)",
    "pricing.plan.free.feat2": "Realtime subtitles (Text-only)",
    "pricing.plan.free.feat3": "7-day online transcript retention",
    "pricing.plan.free.feat4": "15-minute room duration limit",
    "pricing.plan.pro.feat1": "1-on-1 & Broadcast (3 languages, 100 seats)",
    "pricing.plan.pro.feat2": "Neural TTS voices + profanity masking",
    "pricing.plan.pro.feat3": "Room passcode + scheduled rooms",
    "pricing.plan.pro.feat4": "Export .txt/.md (30 days) + source AI Summary",
    "pricing.plan.business.feat1":
      "Broadcast 6 languages, 300 seats, 3 concurrent rooms",
    "pricing.plan.business.feat2": "Male/Female voice + 3 Co-Hosts + Custom Logo",
    "pricing.plan.business.feat3": "Full .txt/.srt/.vtt/.csv export (90 days)",
    "pricing.plan.business.feat4":
      "Multilingual AI Summary + Auto Top-up + VAT",
    "pricing.plan.enterprise.feat1":
      "Broadcast 10 languages, 1,000 seats, 10 concurrent rooms",
    "pricing.plan.enterprise.feat2": "Full White-label + 10 Co-Host Speakers",
    "pricing.plan.enterprise.feat3": "Unlimited vocabularies + CSV Import",
    "pricing.plan.enterprise.feat4": "365-day retention + Analytics PDF",
    "pricing.sim.title": "Credit Burn Rate Simulator",
    "pricing.sim.subtitle":
      "Adjust room configuration to estimate Credit consumption per minute (billed accurately per second).",
    "pricing.sim.targetLangsLabel": "Concurrent target languages",
    "pricing.sim.targetLangsValue": "{count} languages",
    "pricing.sim.listenersLabel": "Online listeners",
    "pricing.sim.listenersValue": "{count} listeners",
    "pricing.sim.ttsLabel": "Enable Neural TTS voices (Polly + Azure vi-VN)",
    "pricing.sim.burnRateLabel": "Estimated Burn Rate",
    "pricing.sim.burnRateValue": "{rate} Cr / min",
    "pricing.sim.durationLabel": "Duration on {name} ({credits})",
    "pricing.sim.durationValue": "~{minutes} min",
    "pricing.topup.title": "3 fixed Top-up packs (never expire)",
    "pricing.topup.subtitle":
      "Top up anytime via Stripe or VietQR and automatically receive your subscription tier's % bonus.",
    "pricing.topup.baseCredits": "{credits} base",
    "pricing.matrix.title": "Detailed feature comparison across {count} plans",
    "pricing.matrix.subtitle":
      "All limits and features unlock immediately upon upgrading.",
    "pricing.matrix.featureHeader": "Feature",
    "pricing.matrix.supportedAria": "Supported",
    "pricing.matrix.unsupportedAria": "Not supported",
    "pricing.matrix.group.rooms": "Rooms & controls",
    "pricing.matrix.row.roomMode": "Room modes",
    "pricing.matrix.val.modeBroadcast": "1-on-1 & Broadcast",
    "pricing.matrix.row.targetLangs": "Concurrent target languages",
    "pricing.matrix.row.maxListeners": "Max listener capacity",
    "pricing.matrix.row.concurrentRooms": "Concurrent active rooms",
    "pricing.matrix.val.freeConcurrent": "1 (max 15m)",
    "pricing.matrix.row.passcodeSchedule": "Room passcode & scheduling",
    "pricing.matrix.row.coHosts": "Multiple speakers (Co-Hosts)",
    "pricing.matrix.row.branding": "Listener room branding",
    "pricing.matrix.val.customBranding": "Custom Logo/Colors",
    "pricing.matrix.group.ai": "AI & voices",
    "pricing.matrix.row.neuralTts": "Neural TTS voices (Polly + Azure vi-VN)",
    "pricing.matrix.row.voiceGender": "Male / Female voice selection",
    "pricing.matrix.row.profanity": "Profanity Masking",
    "pricing.matrix.row.vocabularies": "Custom vocabularies",
    "pricing.matrix.val.vocabPro": "2 sets (50 terms)",
    "pricing.matrix.val.vocabBusiness": "10 sets (256 terms)",
    "pricing.matrix.val.vocabEnterprise": "Unlimited + CSV",
    "pricing.matrix.group.transcripts": "Transcripts & post-session",
    "pricing.matrix.row.retention": "S3 transcript retention",
    "pricing.matrix.val.days": "{count} days",
    "pricing.matrix.row.exportFormats": "Transcript export formats",
    "pricing.matrix.val.onlineOnly": "Online view only",
    "pricing.matrix.val.fullFormats": "All formats",
    "pricing.matrix.row.listenerDownload": "Allow listeners to download",
    "pricing.matrix.row.aiSummary": "AI meeting summary (Bedrock)",
    "pricing.matrix.val.summarySource": "Source language (15 Cr)",
    "pricing.matrix.val.summaryMulti": "Multilingual (25 Cr)",
    "pricing.matrix.row.analytics": "Session analytics",
    "pricing.matrix.val.analyticsBasic": "Basic",
    "pricing.matrix.val.analyticsCsv": "Detailed + CSV",
    "pricing.matrix.val.analyticsPdf": "Detailed + PDF",
    "pricing.matrix.group.billing": "Billing & support",
    "pricing.matrix.row.softDegrade": "Soft-degrade TTS below 1 minute",
    "pricing.matrix.row.autoTopup": "Auto Top-up Credit packs",
    "pricing.matrix.row.vatInvoice": "Enterprise VAT invoices (PDF)",
    "pricing.faq.title": "Frequently asked questions about plans & Credit wallet",
    "pricing.faq.q1": "How do the 3 Credit buckets and expiration rules work?",
    "pricing.faq.a1":
      "Expiring Credits are always deducted first in strict order: Promo Credits (30-day validity) -> Plan Credits (granted monthly, reset at cycle end) -> Top-up Credits (never expire).",
    "pricing.faq.q2":
      "If I cancel renewal or downgrade to FREE, do I lose Top-up Credits or old transcripts?",
    "pricing.faq.a2":
      "No. All Top-up Credits are preserved 100% for future use. Completed room transcripts keep their original retention period plus a 14-day download grace period.",
    "pricing.faq.q3": "How is 1-on-1 full-duplex mode billed in Credits?",
    "pricing.faq.a3":
      "Because both participants can speak simultaneously (two parallel STT & MT streams), spoken audio duration from both microphones is metered accurately per second against the Host's wallet.",
    "pricing.faq.q4":
      "Am I charged Credits if an AI provider experiences a 5xx error?",
    "pricing.faq.a4":
      "Never. Any audio frames or translated/synthesized characters that fail with a provider 5xx error are completely excluded from billing (0 Cr).",

    "help.nav.terms": "Terms of Service",
    "help.nav.privacy": "Privacy Policy",
    "help.nav.back": "Back",
    "help.badge": "Help Center",
    "help.title": "Help Center",
    "help.subtitle":
      "Find quick answers about accounts, translation rooms, Credits, Host/Listener permissions, transcripts, and security. Still need help? Contact our support team below.",
    "help.supportTitle": "Still need assistance?",
    "help.faq.searchPlaceholder": "Search questions...",
    "help.faq.empty":
      "No matching questions found. Try another keyword or contact support below.",
    "help.faq.cat.account.title": "Account & sign-in",
    "help.faq.cat.account.q1": "How do I register a Host account?",
    "help.faq.cat.account.a1":
      "Sign up with your email and password—no payment card required for Free. Your account is verified via Amazon Cognito before creating rooms.",
    "help.faq.cat.account.q2": "What if I forget my password?",
    "help.faq.cat.account.a2":
      "Select \"Forgot password\" on the sign-in page to receive a secure reset email via Amazon Cognito. Refresh tokens live in an HttpOnly cookie so you can revoke sessions across all devices.",
    "help.faq.cat.account.q3":
      "How do I delete my account and all personal data?",
    "help.faq.cat.account.a3":
      "You can request account and personal data deletion in account settings or by contacting support email under GDPR/PDPA privacy rights.",
    "help.faq.cat.rooms.title": "Translation rooms & real-time AI",
    "help.faq.cat.rooms.q1": "What is the translation latency inside a room?",
    "help.faq.cat.rooms.a1":
      "Each utterance is transcribed, translated, and delivered under 500ms, even when translating in parallel across multiple target languages.",
    "help.faq.cat.rooms.q2": "How many listeners can join a single room?",
    "help.faq.cat.rooms.a2":
      "Up to 1,000 listeners per room via AWS AppSync Events fan-out instead of individual direct connections.",
    "help.faq.cat.rooms.q3":
      "Will subtitles be lost if the connection drops mid-session?",
    "help.faq.cat.rooms.a3":
      "No. Audio is buffered for 10 seconds in Redis with graceful handover during server restarts so in-progress utterances are never lost.",
    "help.faq.cat.billing.title": "Credits & billing",
    "help.faq.cat.billing.q1": "How much is 1 Credit worth?",
    "help.faq.cat.billing.a1":
      "1 USD = 100 Credits. Every platform feature is metered and deducted in Credits.",
    "help.faq.cat.billing.q2":
      "In what order are the Credit wallet buckets deducted?",
    "help.faq.cat.billing.a2":
      "The 3-bucket wallet deducts in order: Promo Credits (expiring) first, then Plan Credits (reset at cycle end), and finally Top-up Credits (never expire).",
    "help.faq.cat.billing.q3":
      "Will I be charged Credits if an AI provider errors during my session?",
    "help.faq.cat.billing.a3":
      "No. Any audio frames or characters that encounter a 5xx error from an AI provider are completely free (0 Cr).",
    "help.faq.cat.billing.q4": "Which payment methods are supported?",
    "help.faq.cat.billing.a4":
      "We support Stripe (international cards) and VietQR.",
    "help.faq.cat.roles.title": "Host & Listener permissions",
    "help.faq.cat.roles.q1": "How do Host and Listener roles differ?",
    "help.faq.cat.roles.a1":
      "The Host creates the room, pays for usage, and controls room settings. Listeners join via link or room code at no personal charge and only receive subtitles/audio enabled by the Host.",
    "help.faq.cat.roles.q2": "Can Listeners download meeting transcripts?",
    "help.faq.cat.roles.a2":
      "Only when the Host explicitly enables transcript downloads for that room.",
    "help.faq.cat.transcripts.title": "Transcripts & AI summary",
    "help.faq.cat.transcripts.q1": "How long are transcripts retained?",
    "help.faq.cat.transcripts.a1":
      "Retention depends on the plan active when the room ends: FREE 7 days, PRO 30 days, BUSINESS 90 days, ENTERPRISE 365 days.",
    "help.faq.cat.transcripts.q2":
      "Who can generate an AI summary for a meeting?",
    "help.faq.cat.transcripts.a2":
      "Only the Host can trigger AI summary generation. If a cached summary already exists, replaying it is free; otherwise it is generated and billed once.",
    "help.faq.cat.transcripts.q3": "Which export formats are available?",
    "help.faq.cat.transcripts.a3":
      "Transcripts can be exported as .txt, .srt, .vtt, and .csv alongside the AI summary.",
    "help.faq.cat.security.title": "Security & privacy",
    "help.faq.cat.security.q1":
      "Are audio streams and subtitles encrypted in transit?",
    "help.faq.cat.security.a1":
      "Yes. All connections use HTTPS/WSS (TLS) throughout the entire translation session.",
    "help.faq.cat.security.q2": "How long are AI voice (TTS) files stored?",
    "help.faq.cat.security.a2":
      "At most 24 hours on Amazon S3, after which they are permanently deleted.",
    "help.faq.cat.security.q3": "In which region is my data processed?",
    "help.faq.cat.security.a3":
      "Data is processed in AWS Singapore (ap-southeast-1) and Azure AI Speech southeastasia for Vietnamese, Thai, and Indonesian voices.",

    "privacy.badge": "Security & privacy",
    "privacy.updatedAt": "Last updated: 2026-11-19",
    "privacy.title": "Privacy Policy",
    "privacy.subtitle":
      "VoiceBridge AI is committed to protecting your voice data, conference transcripts, and account information under modern security standards.",
    "privacy.contactTitle":
      "Security inquiries or personal data deletion requests:",
    "privacy.s1.title": "1. Data we collect",
    "privacy.s1.p1":
      "Host account data: full name, email address, default language, timezone, and VAT billing details (when provided by you).",
    "privacy.s1.p2":
      "Session data: inbound audio streams when your microphone is active, recognized/translated text, and metering telemetry for Credit reconciliation (spoken seconds, characters, listener count).",
    "privacy.s1.p3":
      "Payment data: we store only transaction and reference IDs from Stripe/VietQR and never store raw credit card numbers (PAN) or CVV codes.",
    "privacy.s2.title": "2. Audio processing & AI providers",
    "privacy.s2.p1":
      "Audio streams are encrypted via HTTPS/WSS (TLS) and buffered temporarily for at most 10 seconds in internal Singapore Redis (AWS ap-southeast-1) to ensure zero dropped words during server handovers.",
    "privacy.s2.p2":
      "Speech and text are processed in real time via Amazon Transcribe, Amazon Translate, Amazon Polly, Amazon Bedrock, and Azure AI Speech (Singapore southeastasia for Vietnamese) to deliver live translations.",
    "privacy.s3.title": "3. Retention & automatic deletion",
    "privacy.s3.p1":
      "AI voice audio files (TTS .mp3): used solely for live session playback and permanently deleted from Amazon S3 after 24 hours.",
    "privacy.s3.p2":
      "Transcripts & AI summaries on S3: retained according to the plan active when the room ends (FREE: 7 days, PRO: 30 days, BUSINESS: 90 days, ENTERPRISE: 365 days) and automatically deleted upon expiration.",
    "privacy.s3.p3":
      "Listeners can only download transcripts if the Host explicitly enables downloads for that room.",
    "privacy.s4.title": "4. Session security & auditing",
    "privacy.s4.p1":
      "Host authentication uses Amazon Cognito (JWT RS256 via JWKS). Refresh tokens are stored exclusively in HttpOnly cookies to mitigate XSS and support instant revocation across all devices.",
    "privacy.s4.p2":
      "All administrative actions are recorded in immutable Audit Logs.",
    "privacy.s5.title": "5. Privacy rights & data deletion (GDPR / PDPA)",
    "privacy.s5.p1":
      "Listener screens always display a clear notice that the session is being translated and transcribed by AI.",
    "privacy.s5.p2":
      "Hosts retain full control to delete individual room transcripts anytime or request account and personal data deletion via account settings or by contacting {supportEmail}.",

    "terms.badge": "Legal document",
    "terms.updatedAt": "Last updated: 2026-11-19",
    "terms.title": "Terms of Service",
    "terms.subtitle":
      "By registering an account or using VoiceBridge AI real-time translation services, you agree to comply with the terms below.",
    "terms.contactTitle":
      "Questions about these terms or Enterprise agreements?",
    "terms.s1.title": "1. Service scope & accounts",
    "terms.s1.p1":
      "VoiceBridge AI provides a real-time speech translation and live captioning platform (Speech-to-Speech & Speech-to-Text) for 1-on-1 conversations and multilingual Broadcast events.",
    "terms.s1.p2":
      "Hosts are responsible for safeguarding account credentials, spoken room content, and notifying participants that the session is AI-translated and transcribed.",
    "terms.s1.p3":
      "Listeners joining via link or room code incur no personal fees and receive only the subtitles/audio permitted by the Host.",
    "terms.s2.title": "2. Plans, 3-bucket Credit wallet & payments",
    "terms.s2.p1":
      "The service unit is the Credit (1 USD = 100 Credits). Four fixed monthly subscription plans (FREE, PRO, BUSINESS, ENTERPRISE) and three fixed top-up packs (PACK_S, PACK_M, PACK_L) are offered.",
    "terms.s2.p2":
      "Each wallet maintains 3 Credit buckets deducted in priority order: Promo Credits (expiring) -> Plan Credits (reset at cycle end) -> Top-up Credits (non-expiring, preserved even on downgrade).",
    "terms.s2.p3":
      "Upgrades start a new 30-day cycle and unlock plan entitlements immediately after payment via Stripe or VietQR. Canceling renewal preserves current plan benefits until the end of the paid cycle.",
    "terms.s3.title": "3. Per-second billing & cost protection",
    "terms.s3.p1":
      "Room usage is metered and deducted accurately per second (Per-Second Billing) based on spoken duration (after VAD silence filtering), translated characters, TTS characters when listeners enable audio, and listener-seconds.",
    "terms.s3.p2":
      "Any audio frames or characters encountering a 5xx error from an AI provider are excluded from Credit billing (0 Cr).",
    "terms.s3.p3":
      "Sessions automatically soft-degrade TTS audio (if enabled) when under 1 estimated minute of Credits remains and close safely when balance reaches 0 Credits.",
    "terms.s4.title": "4. Acceptable use & anti-abuse policy",
    "terms.s4.p1":
      "Using the service to transmit unlawful or infringing content or creating bulk accounts with disposable emails to abuse trial Credits (Welcome Bonus) is strictly prohibited.",
    "terms.s4.p2":
      "VoiceBridge AI reserves the right to suspend accounts or terminate active rooms immediately upon detecting payment fraud or serious violations of these terms.",
    "terms.s5.title": "5. Refunds & contact",
    "terms.s5.p1":
      "Refund requests for technical billing errors or duplicate payments are accepted within 7 days via {supportEmail} with your transaction ID.",
    "terms.s5.p2":
      "We will notify registered account emails at least 14 days in advance of any material changes to these Terms of Service.",
  },
};
