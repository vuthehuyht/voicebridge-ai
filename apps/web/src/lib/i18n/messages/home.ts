import type { LocaleMessages } from "../types";

type DemoLang = "en" | "vi" | "ja" | "ko";
type DemoLineKey = `demo.line.${DemoLang}.${1 | 2 | 3}`;
type ScenarioId = "conference" | "partner" | "launch";
type StepKey = `step${1 | 2 | 3 | 4}${"Title" | "Desc"}`;
type ScenarioKey = `scenarios.${ScenarioId}.${"title" | "pain" | StepKey}`;
type FaqKey = `faq.${"q" | "a"}${1 | 2 | 3 | 4 | 5}`;
type PlanId = "free" | "pro" | "business" | "enterprise";
type PlanKey =
  `pricing.${PlanId}.${"for" | "cta" | "f1" | "f2" | "f3" | "f4"}`;

export type HomeMessageKey =
  // Nav
  | "nav.useCases"
  | "nav.features"
  | "nav.pricing"
  | "nav.faq"
  | "nav.login"
  | "nav.tryFree"
  | "nav.sectionsAria"
  // Hero
  | "hero.eyebrow"
  | "hero.titleLine1"
  | "hero.titleLine2"
  | "hero.lead"
  | "hero.ctaPrimary"
  | "hero.ctaSecondary"
  | "hero.trustNoCard"
  | "hero.trustNoAccount"
  | "hero.trustFreeLimit"
  // Simulated demo (decorative; lines are content, identical in both locales)
  | "demo.caption"
  | "demo.speakerName"
  | "demo.speakerRole"
  | "demo.liveBadge"
  | "demo.roomTitle"
  | "demo.panelTitle"
  | "demo.voiceToggle"
  | "demo.watching"
  | "demo.listeners"
  | "demo.chip.vi"
  | "demo.chip.ja"
  | "demo.chip.ko"
  | "demo.chipsAria"
  | "demo.pause"
  | "demo.play"
  | DemoLineKey
  // Stat strip
  | "stats.instantValue"
  | "stats.instantLabel"
  | "stats.listenersValue"
  | "stats.listenersLabel"
  | "stats.langsValue"
  | "stats.langsLabel"
  | "stats.appsValue"
  | "stats.appsLabel"
  // Scenarios
  | "scenarios.eyebrow"
  | "scenarios.title"
  | "scenarios.lead"
  | "scenarios.tablistAria"
  | `scenarios.tab.${ScenarioId}`
  | ScenarioKey
  | "scenarios.also"
  | "scenarios.conference.qrTitle"
  | "scenarios.conference.qrEvent"
  | "scenarios.partner.msg1Speaker"
  | "scenarios.partner.msg1Text"
  | "scenarios.partner.msg1Translation"
  | "scenarios.partner.msg2Speaker"
  | "scenarios.partner.msg2Text"
  | "scenarios.partner.msg2Translation"
  | "scenarios.partner.msg3Speaker"
  | "scenarios.partner.msg3Text"
  | "scenarios.partner.msg3Translation"
  | "scenarios.launch.eventTitle"
  | "scenarios.launch.liveBadge"
  | "scenarios.launch.listening"
  | "scenarios.launch.shareTitle"
  | "scenarios.launch.shareDesc"
  // Features
  | "features.eyebrow"
  | "features.title"
  | "features.lead"
  | "features.subtitles.title"
  | "features.subtitles.desc"
  | "features.voice.title"
  | "features.voice.desc"
  | "features.qr.title"
  | "features.qr.desc"
  | "features.twoWay.title"
  | "features.twoWay.desc"
  | "features.comingSoon"
  | "features.transcript.title"
  | "features.transcript.desc"
  | "features.transcript.sampleTitle"
  | "features.transcript.sample1"
  | "features.transcript.sample2"
  | "features.transcript.sample3"
  | "features.transcript.formatsNote"
  // Fit
  | "fit.eyebrow"
  | "fit.title"
  | "fit.lead"
  | "fit.yesTitle"
  | `fit.yes${1 | 2 | 3 | 4}`
  | "fit.noTitle"
  | `fit.no${1 | 2 | 3 | 4}`
  // Pricing
  | "pricing.eyebrow"
  | "pricing.title"
  | "pricing.lead"
  | "pricing.popular"
  | "pricing.perMonth"
  | PlanKey
  | "pricing.note"
  | "pricing.fullLink"
  // FAQ
  | "faq.eyebrow"
  | "faq.title"
  | FaqKey
  // Final CTA
  | "cta.title"
  | "cta.subtitle"
  | "cta.button"
  // Metadata
  | "meta.title"
  | "meta.description"
  | "meta.ogTagline";

/** Question/answer key pairs shared by the FAQ section and the FAQPage JSON-LD. */
export const HOME_FAQ_KEYS: ReadonlyArray<{ q: FaqKey; a: FaqKey }> = [
  { q: "faq.q1", a: "faq.a1" },
  { q: "faq.q2", a: "faq.a2" },
  { q: "faq.q3", a: "faq.a3" },
  { q: "faq.q4", a: "faq.a4" },
  { q: "faq.q5", a: "faq.a5" },
];

// The simulated demo shows the same scripted speech whatever the UI locale is.
const DEMO_LINES: Record<DemoLineKey, string> = {
  "demo.line.en.1": "Thank you all for joining us today.",
  "demo.line.en.2": "Last year we served more than two thousand businesses.",
  "demo.line.en.3": "Today we're launching three new products for Southeast Asia.",
  "demo.line.vi.1": "Cảm ơn quý vị đã có mặt tại hội nghị hôm nay.",
  "demo.line.vi.2": "Năm vừa qua chúng tôi đã phục vụ hơn hai nghìn doanh nghiệp.",
  "demo.line.vi.3": "Hôm nay chúng tôi ra mắt ba sản phẩm mới cho thị trường Đông Nam Á.",
  "demo.line.ja.1": "本日はお集まりいただきありがとうございます。",
  "demo.line.ja.2": "昨年は2,000社以上の企業にサービスを提供しました。",
  "demo.line.ja.3": "本日、東南アジア向けの新製品を3つ発表します。",
  "demo.line.ko.1": "오늘 참석해 주신 모든 분께 감사드립니다.",
  "demo.line.ko.2": "작년에 저희는 2,000개 이상의 기업에 서비스를 제공했습니다.",
  "demo.line.ko.3": "오늘 동남아시아를 위한 신제품 세 가지를 출시합니다.",
};

export const homeMessages: LocaleMessages<HomeMessageKey> = {
  vi: {
    "nav.useCases": "Tình huống sử dụng",
    "nav.features": "Tính năng",
    "nav.pricing": "Bảng giá",
    "nav.faq": "Câu hỏi",
    "nav.login": "Đăng nhập",
    "nav.tryFree": "Dùng thử miễn phí",
    "nav.sectionsAria": "Các phần của trang",
    "hero.eyebrow": "Phiên dịch trực tiếp bằng AI",
    "hero.titleLine1": "Bạn nói tiếng của bạn.",
    "hero.titleLine2": "Người nghe hiểu bằng tiếng của họ.",
    "hero.lead":
      "Diễn giả cứ nói như bình thường. Người nghe quét mã QR, chọn ngôn ngữ và đọc phụ đề, hoặc nghe giọng đọc, ngay trên điện thoại của mình. Không cần cài ứng dụng, không cần thuê phiên dịch cabin.",
    "hero.ctaPrimary": "Thử miễn phí cuộc họp 1-1",
    "hero.ctaSecondary": "Xem cách hoạt động",
    "hero.trustNoCard": "Không cần thẻ thanh toán",
    "hero.trustNoAccount": "Người nghe không cần tài khoản",
    "hero.trustFreeLimit": "Gói Free: tối đa 15 phút",
    "demo.caption": "Bản mô phỏng · bấm đổi ngôn ngữ",
    "demo.speakerName": "Jason Lee",
    "demo.speakerRole": "Diễn giả · English",
    "demo.liveBadge": "LIVE",
    "demo.roomTitle": "Hội nghị khách hàng 2026",
    "demo.panelTitle": "Phụ đề trực tiếp",
    "demo.voiceToggle": "Nghe giọng đọc",
    "demo.watching": "Đang theo dõi",
    "demo.listeners": "{count} người",
    "demo.chip.vi": "Tiếng Việt",
    "demo.chip.ja": "日本語",
    "demo.chip.ko": "한국어",
    "demo.chipsAria": "Chọn ngôn ngữ phụ đề",
    "demo.pause": "Tạm dừng bản mô phỏng",
    "demo.play": "Tiếp tục bản mô phỏng",
    ...DEMO_LINES,
    "stats.instantValue": "Tức thì",
    "stats.instantLabel": "phụ đề hiện ngay khi diễn giả nói",
    "stats.listenersValue": "1.000",
    "stats.listenersLabel": "người nghe trong một phòng",
    "stats.langsValue": "10",
    "stats.langsLabel": "ngôn ngữ dịch cùng lúc",
    "stats.appsValue": "0 ứng dụng",
    "stats.appsLabel": "người nghe chỉ cần quét QR",
    "scenarios.eyebrow": "Tình huống sử dụng",
    "scenarios.title": "Bạn đang cần dịch trong tình huống nào?",
    "scenarios.lead": "Chọn tình huống giống bạn nhất để xem VoiceBridge giải quyết thế nào.",
    "scenarios.tablistAria": "Tình huống sử dụng",
    "scenarios.tab.conference": "Hội thảo quốc tế",
    "scenarios.tab.partner": "Họp với đối tác nước ngoài",
    "scenarios.tab.launch": "Hội nghị khách hàng, ra mắt sản phẩm",
    "scenarios.conference.title": "Hàng trăm khách mời, mỗi người một ngôn ngữ",
    "scenarios.conference.pain":
      "Thuê phiên dịch cabin cho từng thứ tiếng rất đắt, và khách nói ngôn ngữ ít phổ biến thường bị bỏ lại.",
    "scenarios.conference.step1Title": "Trước giờ diễn",
    "scenarios.conference.step1Desc":
      "Tạo phòng, chọn ngôn ngữ của diễn giả và các ngôn ngữ cần dịch. Thử mic miễn phí.",
    "scenarios.conference.step2Title": "Khi khách vào hội trường",
    "scenarios.conference.step2Desc":
      "Chiếu mã QR lên màn hình. Khách quét, chọn ngôn ngữ, không cần đăng ký.",
    "scenarios.conference.step3Title": "Trong lúc diễn",
    "scenarios.conference.step3Desc":
      "Phụ đề chạy trên điện thoại từng người. Ai muốn thì đeo tai nghe để nghe giọng đọc.",
    "scenarios.conference.step4Title": "Sau sự kiện",
    "scenarios.conference.step4Desc":
      "Có ngay biên bản đầy đủ và bản tóm tắt AI để gửi cho khách mời.",
    "scenarios.conference.qrTitle": "Quét để xem phụ đề",
    "scenarios.conference.qrEvent": "Hội thảo Fintech châu Á 2026",
    "scenarios.partner.title": "Bạn nói tiếng mẹ đẻ, đối tác đọc bằng tiếng của họ",
    "scenarios.partner.pain":
      "Nói tiếng Anh \"bập bõm\" dễ hiểu sai điều khoản, còn mang theo phiên dịch viên cho mỗi buổi họp thì tốn kém và kém riêng tư.",
    "scenarios.partner.step1Title": "Mở phòng họp 1-1",
    "scenarios.partner.step1Desc":
      "Chọn tiếng của bạn và tiếng của đối tác. Cần riêng tư thì đặt mật khẩu phòng (gói Pro trở lên).",
    "scenarios.partner.step2Title": "Gửi link cho đối tác",
    "scenarios.partner.step2Desc": "Đối tác mở trên điện thoại hoặc laptop, không cần cài gì.",
    "scenarios.partner.step3Title": "Cứ nói tiếng mẹ đẻ",
    "scenarios.partner.step3Desc":
      "Đối tác đọc phụ đề lời bạn nói bằng tiếng của họ, gần như ngay lập tức. Họp hai chiều, khi cả hai cùng nói, sắp ra mắt.",
    "scenarios.partner.step4Title": "Chốt lại bằng văn bản",
    "scenarios.partner.step4Desc":
      "Biên bản song ngữ và danh sách việc cần làm để gửi cho đối tác.",
    "scenarios.partner.msg1Speaker": "Bạn · Tiếng Việt",
    "scenarios.partner.msg1Text": "Bên em có thể giao lô đầu tiên vào cuối tháng Ba.",
    "scenarios.partner.msg1Translation": "第一便は3月末に納品できます。",
    "scenarios.partner.msg2Speaker": "Bạn · Tiếng Việt",
    "scenarios.partner.msg2Text": "Bên em sẽ gửi kèm báo cáo kiểm định chất lượng.",
    "scenarios.partner.msg2Translation": "品質検査の報告書も添付してお送りします。",
    "scenarios.partner.msg3Speaker": "Bạn · Tiếng Việt",
    "scenarios.partner.msg3Text": "Anh kiểm tra giúp em kế hoạch giao hàng tuần này nhé.",
    "scenarios.partner.msg3Translation": "今週の出荷スケジュールをご確認ください。",
    "scenarios.launch.title": "Mọi khách hàng đều nghe trọn thông điệp",
    "scenarios.launch.pain":
      "Buổi ra mắt chuẩn bị hàng tháng, nhưng khách nước ngoài chỉ hiểu được một nửa, và nội dung trôi đi ngay khi sự kiện kết thúc.",
    "scenarios.launch.step1Title": "Chuẩn bị phòng trước giờ diễn",
    "scenarios.launch.step1Desc": "Chọn ngôn ngữ cần dịch, thử mic và tải sẵn mã QR của phòng.",
    "scenarios.launch.step2Title": "In QR lên thư mời, standee",
    "scenarios.launch.step2Desc": "Khách vào phòng ngay khi ngồi xuống ghế.",
    "scenarios.launch.step3Title": "Theo dõi trực tiếp",
    "scenarios.launch.step3Desc":
      "Xem có bao nhiêu người đang nghe ngay trong lúc diễn.",
    "scenarios.launch.step4Title": "Gửi lại nội dung sau buổi",
    "scenarios.launch.step4Desc":
      "Chia sẻ link biên bản và tóm tắt cho cả người không tới được.",
    "scenarios.launch.eventTitle": "Ra mắt sản phẩm Q1",
    "scenarios.launch.liveBadge": "LIVE · 42:18",
    "scenarios.launch.listening": "người đang nghe",
    "scenarios.launch.shareTitle": "Link xem lại đã sẵn sàng",
    "scenarios.launch.shareDesc": "Biên bản + tóm tắt AI · hết hạn sau 30 ngày",
    "scenarios.also": "Cũng phù hợp cho lớp học và buổi đào tạo có học viên quốc tế.",
    "features.eyebrow": "Tính năng",
    "features.title": "Mọi thứ cho một buổi nói chuyện nhiều ngôn ngữ",
    "features.lead": "Từ lúc diễn giả cầm mic tới khi biên bản được gửi đi.",
    "features.subtitles.title": "Phụ đề trực tiếp",
    "features.subtitles.desc":
      "Mỗi người nghe chọn ngôn ngữ của mình. Câu chữ hiện ra gần như cùng lúc với lời nói.",
    "features.voice.title": "Giọng đọc bản dịch",
    "features.voice.desc":
      "Không tiện nhìn màn hình? Đeo tai nghe và nghe bản dịch bằng giọng đọc tự nhiên.",
    "features.qr.title": "Quét QR là vào",
    "features.qr.desc":
      "Không cài ứng dụng, không đăng ký. Buổi họp cần riêng tư thì đặt mật khẩu phòng (gói Pro trở lên).",
    "features.twoWay.title": "Họp hai chiều",
    "features.twoWay.desc": "Hai người nói hai thứ tiếng, mỗi bên đọc phụ đề bằng tiếng của mình.",
    "features.comingSoon": "Sắp ra mắt",
    "features.transcript.title": "Biên bản và tóm tắt AI",
    "features.transcript.desc":
      "Buổi họp kết thúc là có biên bản đầy đủ theo từng ngôn ngữ. Bấm một nút để AI tóm tắt ý chính, quyết định và việc cần làm. Gửi link cho người vắng mặt, có hạn dùng và thu hồi được.",
    "features.transcript.sampleTitle": "Tóm tắt AI",
    "features.transcript.sample1": "Ra mắt 3 sản phẩm cho Đông Nam Á, mở bán từ 1/4.",
    "features.transcript.sample2": "Ưu tiên kênh phân phối tại Việt Nam và Thái Lan.",
    "features.transcript.sample3": "Việc cần làm: gửi bảng giá đại lý trước 15/3.",
    "features.transcript.formatsNote": "Định dạng tải về tùy theo gói.",
    "fit.eyebrow": "Có phù hợp với bạn?",
    "fit.title": "Nói thật: khi nào nên dùng, khi nào chưa",
    "fit.lead": "Chúng tôi muốn bạn chọn đúng công cụ, kể cả khi đó không phải là VoiceBridge.",
    "fit.yesTitle": "Phù hợp nếu bạn",
    "fit.yes1": "Có người nghe nói ngôn ngữ khác với diễn giả.",
    "fit.yes2": "Muốn tiết kiệm so với thuê phiên dịch cho từng thứ tiếng.",
    "fit.yes3": "Cần biên bản và tóm tắt sau buổi nói chuyện.",
    "fit.yes4": "Người nghe có điện thoại và kết nối internet.",
    "fit.noTitle": "Chưa phù hợp nếu bạn",
    "fit.no1":
      "Cần bản dịch có giá trị pháp lý hoặc phiên dịch viên có chứng chỉ (tòa án, y khoa).",
    "fit.no2": "Nhiều người nói chen nhau cùng lúc. Máy dịch tốt nhất khi mỗi lúc một người nói.",
    "fit.no3": "Địa điểm không có internet ổn định.",
    "fit.no4": "Cần dịch tài liệu, văn bản. VoiceBridge chỉ dịch lời nói.",
    "pricing.eyebrow": "Bảng giá",
    "pricing.title": "Dùng bao nhiêu, trả bấy nhiêu",
    "pricing.lead":
      "Mỗi gói có sẵn Credit hằng tháng, trừ theo từng giây thực sự dịch. Thử mic và chuẩn bị phòng luôn miễn phí.",
    "pricing.popular": "Phổ biến nhất",
    "pricing.perMonth": "/tháng",
    "pricing.free.for": "Thử với một cuộc họp nhỏ",
    "pricing.free.f1": "Họp 1-1, tối đa 2 người nghe",
    "pricing.free.f2": "1 ngôn ngữ dịch",
    "pricing.free.f3": "Phiên tối đa 15 phút",
    "pricing.free.f4": "200 Credit dùng thử (1 lần, hạn 30 ngày)",
    "pricing.free.cta": "Bắt đầu miễn phí",
    "pricing.pro.for": "Họp đối tác, hội thảo nhỏ",
    "pricing.pro.f1": "1.800 Credit mỗi tháng",
    "pricing.pro.f2": "Tới 100 người nghe",
    "pricing.pro.f3": "3 ngôn ngữ cùng lúc",
    "pricing.pro.f4": "Giọng đọc bản dịch",
    "pricing.pro.cta": "Chọn Pro",
    "pricing.business.for": "Hội nghị, sự kiện doanh nghiệp",
    "pricing.business.f1": "6.000 Credit mỗi tháng",
    "pricing.business.f2": "Tới 300 người nghe",
    "pricing.business.f3": "6 ngôn ngữ cùng lúc",
    "pricing.business.f4": "Lưu biên bản 90 ngày",
    "pricing.business.cta": "Chọn Business",
    "pricing.enterprise.for": "Sự kiện quốc tế quy mô lớn",
    "pricing.enterprise.f1": "21.000 Credit mỗi tháng",
    "pricing.enterprise.f2": "Tới 1.000 người nghe",
    "pricing.enterprise.f3": "10 ngôn ngữ cùng lúc",
    "pricing.enterprise.f4": "Lưu biên bản 365 ngày",
    "pricing.enterprise.cta": "Chọn Enterprise",
    "pricing.note": "Cần thêm Credit? Mua gói nạp bất cứ lúc nào.",
    "pricing.fullLink": "Xem bảng so sánh đầy đủ và ước tính chi phí →",
    "faq.eyebrow": "Câu hỏi thường gặp",
    "faq.title": "Còn băn khoăn?",
    "faq.q1": "Người nghe có cần cài ứng dụng hay tạo tài khoản không?",
    "faq.a1":
      "Không. Người nghe chỉ cần quét mã QR bằng camera điện thoại, chọn ngôn ngữ là xem được phụ đề.",
    "faq.q2": "Bản dịch chính xác tới đâu?",
    "faq.a2":
      "VoiceBridge dùng AI nhận diện giọng nói và dịch máy. Kết quả tốt nhất khi diễn giả nói rõ, dùng micro tốt và mỗi lúc chỉ một người nói. Tên riêng và thuật ngữ hiếm đôi khi bị nhận sai. Vì vậy VoiceBridge giúp người nghe hiểu đúng nội dung, nhưng chưa thay thế được phiên dịch viên có chứng chỉ.",
    "faq.q3": "Hỗ trợ những ngôn ngữ nào?",
    "faq.a3":
      "Diễn giả có thể nói tiếng Việt, Anh, Nhật, Hàn, Trung. Người nghe có thể đọc phụ đề bằng 13 ngôn ngữ: Việt, Anh, Nhật, Hàn, Trung, Pháp, Đức, Tây Ban Nha, Thái, Indonesia, Bồ Đào Nha, Nga, Ả Rập. Ngôn ngữ nào cũng có giọng đọc.",
    "faq.q4": "Một buổi hội thảo 1 giờ tốn khoảng bao nhiêu?",
    "faq.a4":
      "Ví dụ: hội thảo 1 giờ có khoảng 45 phút diễn giả thực sự nói, dịch sang 3 ngôn ngữ, 100 người nghe, không bật giọng đọc. Buổi này tốn khoảng 600–700 Credit (~$6–7). Những lúc im lặng không bị tính phí. Gói Pro có 1.800 Credit mỗi tháng, đủ cho gần 3 buổi như vậy.",
    "faq.q5": "Nội dung buổi họp có được bảo mật không?",
    "faq.a5":
      "Mọi kết nối đều được mã hóa. Bạn có thể đặt mật khẩu cho phòng (gói Pro trở lên). Biên bản chỉ được lưu trong thời hạn của gói (7 đến 365 ngày) rồi tự động xóa. Link chia sẻ biên bản có hạn dùng và bạn thu hồi được bất cứ lúc nào. Dữ liệu được đặt tại máy chủ ở Singapore.",
    "cta.title": "Thử ngay với buổi họp tiếp theo của bạn",
    "cta.subtitle":
      "Tạo phòng trong 1 phút. Không cần thẻ thanh toán. Cần thử hội thảo? Gói Pro chỉ $19.",
    "cta.button": "Thử miễn phí cuộc họp 1-1",
    "meta.title": "VoiceBridge AI — Phiên dịch giọng nói trực tiếp cho hội thảo và cuộc họp",
    "meta.description":
      "Phụ đề và giọng đọc dịch trực tiếp cho hội thảo, cuộc họp với đối tác và buổi ra mắt sản phẩm. Người nghe chỉ cần quét mã QR.",
    "meta.ogTagline": "You speak your language. Listeners understand in theirs.",
  },
  en: {
    "nav.useCases": "Use cases",
    "nav.features": "Features",
    "nav.pricing": "Pricing",
    "nav.faq": "FAQ",
    "nav.login": "Sign in",
    "nav.tryFree": "Try for free",
    "nav.sectionsAria": "Page sections",
    "hero.eyebrow": "AI live interpretation",
    "hero.titleLine1": "You speak your language.",
    "hero.titleLine2": "Listeners understand in theirs.",
    "hero.lead":
      "Speakers just talk as usual. Listeners scan a QR code, pick a language and read subtitles, or listen to a voice, right on their own phone. No app to install, no interpreter booth to hire.",
    "hero.ctaPrimary": "Try a free 1-on-1 meeting",
    "hero.ctaSecondary": "See how it works",
    "hero.trustNoCard": "No credit card needed",
    "hero.trustNoAccount": "Listeners need no account",
    "hero.trustFreeLimit": "Free plan: up to 15 minutes",
    "demo.caption": "Simulation · tap to switch language",
    "demo.speakerName": "Jason Lee",
    "demo.speakerRole": "Speaker · English",
    "demo.liveBadge": "LIVE",
    "demo.roomTitle": "Customer Summit 2026",
    "demo.panelTitle": "Live subtitles",
    "demo.voiceToggle": "Listen to voice",
    "demo.watching": "Watching now",
    "demo.listeners": "{count} people",
    "demo.chip.vi": "Tiếng Việt",
    "demo.chip.ja": "日本語",
    "demo.chip.ko": "한국어",
    "demo.chipsAria": "Choose subtitle language",
    "demo.pause": "Pause the simulation",
    "demo.play": "Resume the simulation",
    ...DEMO_LINES,
    "stats.instantValue": "Instant",
    "stats.instantLabel": "subtitles appear as the speaker talks",
    "stats.listenersValue": "1,000",
    "stats.listenersLabel": "listeners in one room",
    "stats.langsValue": "10",
    "stats.langsLabel": "languages translated at once",
    "stats.appsValue": "0 apps",
    "stats.appsLabel": "listeners just scan a QR code",
    "scenarios.eyebrow": "Use cases",
    "scenarios.title": "Where do you need translation?",
    "scenarios.lead": "Pick the situation closest to yours to see how VoiceBridge handles it.",
    "scenarios.tablistAria": "Use cases",
    "scenarios.tab.conference": "International conferences",
    "scenarios.tab.partner": "Meetings with foreign partners",
    "scenarios.tab.launch": "Customer events & product launches",
    "scenarios.conference.title": "Hundreds of guests, each with their own language",
    "scenarios.conference.pain":
      "Hiring booth interpreters for every language is expensive, and guests who speak less common languages are often left out.",
    "scenarios.conference.step1Title": "Before the talk",
    "scenarios.conference.step1Desc":
      "Create a room, choose the speaker's language and the languages to translate into. Mic checks are free.",
    "scenarios.conference.step2Title": "As guests arrive",
    "scenarios.conference.step2Desc":
      "Show the QR code on screen. Guests scan it and pick a language, no sign-up needed.",
    "scenarios.conference.step3Title": "During the talk",
    "scenarios.conference.step3Desc":
      "Subtitles run on everyone's phone. Anyone who prefers can put on headphones and listen to a voice.",
    "scenarios.conference.step4Title": "After the event",
    "scenarios.conference.step4Desc":
      "Get the full transcript and an AI summary right away to send to your guests.",
    "scenarios.conference.qrTitle": "Scan for subtitles",
    "scenarios.conference.qrEvent": "Asia Fintech Summit 2026",
    "scenarios.partner.title": "You speak your language, your partner reads theirs",
    "scenarios.partner.pain":
      "Broken English makes it easy to misread terms, and bringing an interpreter to every meeting is costly and less private.",
    "scenarios.partner.step1Title": "Open a 1-on-1 room",
    "scenarios.partner.step1Desc":
      "Choose your language and your partner's. For privacy, set a room passcode (Pro and above).",
    "scenarios.partner.step2Title": "Send your partner the link",
    "scenarios.partner.step2Desc": "They open it on a phone or laptop, nothing to install.",
    "scenarios.partner.step3Title": "Speak your native language",
    "scenarios.partner.step3Desc":
      "Your partner reads what you say in their own language, almost instantly. Two-way meetings, where both sides speak, are coming soon.",
    "scenarios.partner.step4Title": "Wrap up in writing",
    "scenarios.partner.step4Desc":
      "A bilingual transcript and action items to send to your partner.",
    "scenarios.partner.msg1Speaker": "You · English",
    "scenarios.partner.msg1Text": "We can deliver the first batch by the end of March.",
    "scenarios.partner.msg1Translation": "第一便は3月末に納品できます。",
    "scenarios.partner.msg2Speaker": "You · English",
    "scenarios.partner.msg2Text": "We'll attach the quality inspection report as well.",
    "scenarios.partner.msg2Translation": "品質検査の報告書も添付してお送りします。",
    "scenarios.partner.msg3Speaker": "You · English",
    "scenarios.partner.msg3Text": "Please check this week's delivery plan for us.",
    "scenarios.partner.msg3Translation": "今週の出荷スケジュールをご確認ください。",
    "scenarios.launch.title": "Every customer gets the whole message",
    "scenarios.launch.pain":
      "A launch takes months to prepare, yet foreign guests catch only half of it, and the content is gone once the event ends.",
    "scenarios.launch.step1Title": "Prepare the room before the show",
    "scenarios.launch.step1Desc": "Pick the languages to translate, check the mic and download the room's QR code.",
    "scenarios.launch.step2Title": "Print the QR on invitations and standees",
    "scenarios.launch.step2Desc": "Guests join the moment they sit down.",
    "scenarios.launch.step3Title": "Follow along live",
    "scenarios.launch.step3Desc": "See how many people are listening during the show.",
    "scenarios.launch.step4Title": "Share the content afterwards",
    "scenarios.launch.step4Desc":
      "Send the transcript and summary link, even to people who couldn't attend.",
    "scenarios.launch.eventTitle": "Q1 product launch",
    "scenarios.launch.liveBadge": "LIVE · 42:18",
    "scenarios.launch.listening": "listening now",
    "scenarios.launch.shareTitle": "Replay link is ready",
    "scenarios.launch.shareDesc": "Transcript + AI summary · expires in 30 days",
    "scenarios.also": "Also works for classes and trainings with international learners.",
    "features.eyebrow": "Features",
    "features.title": "Everything for a multilingual talk",
    "features.lead": "From the moment the speaker picks up the mic to when the minutes go out.",
    "features.subtitles.title": "Live subtitles",
    "features.subtitles.desc":
      "Each listener picks their own language. Words appear almost as soon as they are spoken.",
    "features.voice.title": "Translated voice",
    "features.voice.desc":
      "Can't watch the screen? Put on headphones and hear the translation in a natural voice.",
    "features.qr.title": "Scan a QR code to join",
    "features.qr.desc":
      "No app, no sign-up. For private meetings, set a room passcode (Pro and above).",
    "features.twoWay.title": "Two-way meetings",
    "features.twoWay.desc":
      "Two people speak two languages, and each reads subtitles in their own.",
    "features.comingSoon": "Coming soon",
    "features.transcript.title": "Transcripts and AI summaries",
    "features.transcript.desc":
      "When the meeting ends you get a full transcript in every language. One click has AI summarize key points, decisions and action items. Send a link to people who missed it, with an expiry date you can revoke.",
    "features.transcript.sampleTitle": "AI summary",
    "features.transcript.sample1": "Three products launching for Southeast Asia, on sale from April 1.",
    "features.transcript.sample2": "Prioritize distribution channels in Vietnam and Thailand.",
    "features.transcript.sample3": "Action item: send the reseller price list before March 15.",
    "features.transcript.formatsNote": "Download formats depend on your plan.",
    "fit.eyebrow": "Is it right for you?",
    "fit.title": "Honestly: when to use it, and when not yet",
    "fit.lead": "We want you to pick the right tool, even if it isn't VoiceBridge.",
    "fit.yesTitle": "A good fit if you",
    "fit.yes1": "Have listeners who speak a different language from the speaker.",
    "fit.yes2": "Want to save compared with hiring interpreters for each language.",
    "fit.yes3": "Need a transcript and summary after the talk.",
    "fit.yes4": "Have listeners with a phone and an internet connection.",
    "fit.noTitle": "Not a fit yet if you",
    "fit.no1":
      "Need legally binding translation or certified interpreters (courts, healthcare).",
    "fit.no2":
      "Have several people talking over each other. Machine translation works best with one speaker at a time.",
    "fit.no3": "Are at a venue without stable internet.",
    "fit.no4": "Need documents translated. VoiceBridge only translates speech.",
    "pricing.eyebrow": "Pricing",
    "pricing.title": "Pay only for what you use",
    "pricing.lead":
      "Every plan includes monthly Credits, deducted per second of actual translation. Mic checks and room setup are always free.",
    "pricing.popular": "Most popular",
    "pricing.perMonth": "/month",
    "pricing.free.for": "Try it with a small meeting",
    "pricing.free.f1": "1-on-1 meetings, up to 2 listeners",
    "pricing.free.f2": "1 target language",
    "pricing.free.f3": "Sessions up to 15 minutes",
    "pricing.free.f4": "200 trial Credits (one-time, valid 30 days)",
    "pricing.free.cta": "Start for free",
    "pricing.pro.for": "Partner meetings, small conferences",
    "pricing.pro.f1": "1,800 Credits per month",
    "pricing.pro.f2": "Up to 100 listeners",
    "pricing.pro.f3": "3 languages at once",
    "pricing.pro.f4": "Translated voice",
    "pricing.pro.cta": "Choose Pro",
    "pricing.business.for": "Conferences and corporate events",
    "pricing.business.f1": "6,000 Credits per month",
    "pricing.business.f2": "Up to 300 listeners",
    "pricing.business.f3": "6 languages at once",
    "pricing.business.f4": "Transcripts kept 90 days",
    "pricing.business.cta": "Choose Business",
    "pricing.enterprise.for": "Large international events",
    "pricing.enterprise.f1": "21,000 Credits per month",
    "pricing.enterprise.f2": "Up to 1,000 listeners",
    "pricing.enterprise.f3": "10 languages at once",
    "pricing.enterprise.f4": "Transcripts kept 365 days",
    "pricing.enterprise.cta": "Choose Enterprise",
    "pricing.note": "Need more Credits? Buy a top-up pack any time.",
    "pricing.fullLink": "See the full comparison and cost estimator →",
    "faq.eyebrow": "FAQ",
    "faq.title": "Still have questions?",
    "faq.q1": "Do listeners need to install an app or create an account?",
    "faq.a1":
      "No. Listeners just scan the QR code with their phone camera and pick a language to see subtitles.",
    "faq.q2": "How accurate is the translation?",
    "faq.a2":
      "VoiceBridge uses AI speech recognition and machine translation. It works best when the speaker talks clearly, uses a good microphone and only one person speaks at a time. Names and rare terms are sometimes misheard. So VoiceBridge helps listeners understand the content, but it does not replace certified interpreters.",
    "faq.q3": "Which languages are supported?",
    "faq.a3":
      "Speakers can talk in Vietnamese, English, Japanese, Korean or Chinese. Listeners can read subtitles in 13 languages: Vietnamese, English, Japanese, Korean, Chinese, French, German, Spanish, Thai, Indonesian, Portuguese, Russian and Arabic. Every language has a voice.",
    "faq.q4": "Roughly how much does a 1-hour conference cost?",
    "faq.a4":
      "Example: a 1-hour conference with about 45 minutes of actual speech, translated into 3 languages for 100 listeners, without voice. It costs about 600–700 Credits (~$6–7). Silence is never billed. The Pro plan's 1,800 monthly Credits cover almost 3 such events.",
    "faq.q5": "Is my meeting content kept private?",
    "faq.a5":
      "All connections are encrypted. You can set a room passcode (Pro and above). Transcripts are kept only for your plan's retention period (7 to 365 days), then deleted automatically. Transcript share links expire and you can revoke them at any time. Data is hosted on servers in Singapore.",
    "cta.title": "Try it at your next meeting",
    "cta.subtitle":
      "Create a room in 1 minute. No credit card needed. Want to try a conference? Pro is only $19.",
    "cta.button": "Try a free 1-on-1 meeting",
    "meta.title": "VoiceBridge AI — Live speech translation for conferences and meetings",
    "meta.description":
      "Live translated subtitles and voice for conferences, partner meetings and product launches. Listeners just scan a QR code.",
    "meta.ogTagline": "You speak your language. Listeners understand in theirs.",
  },
};
