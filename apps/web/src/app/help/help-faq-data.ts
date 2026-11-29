export interface FaqItem {
  question: string;
  answer: string;
}

export interface FaqCategory {
  id: string;
  title: string;
  items: FaqItem[];
}

export const FAQ_CATEGORIES: FaqCategory[] = [
  {
    id: "account",
    title: "Tài khoản & đăng nhập",
    items: [
      {
        question: "Làm sao để đăng ký tài khoản Host?",
        answer:
          "Đăng ký bằng email và mật khẩu, không cần thẻ thanh toán cho gói Free. Tài khoản được xác thực qua Amazon Cognito trước khi bạn có thể tạo phòng dịch.",
      },
      {
        question: "Tôi quên mật khẩu thì phải làm sao?",
        answer:
          "Chọn \"Quên mật khẩu\" ở trang đăng nhập, hệ thống gửi email đặt lại mật khẩu an toàn qua Amazon Cognito. Refresh Token được lưu trong HttpOnly Cookie nên bạn có thể thu hồi phiên đăng nhập trên mọi thiết bị.",
      },
      {
        question: "Tôi muốn xóa tài khoản và toàn bộ dữ liệu cá nhân?",
        answer:
          "Bạn có thể yêu cầu xóa tài khoản và dữ liệu cá nhân trong cài đặt tài khoản hoặc liên hệ email hỗ trợ, theo đúng quyền riêng tư GDPR/PDPA.",
      },
    ],
  },
  {
    id: "rooms",
    title: "Phòng dịch & phiên dịch AI thời gian thực",
    items: [
      {
        question: "Độ trễ dịch thuật trong phòng là bao nhiêu?",
        answer:
          "Mỗi câu nói được nhận diện, dịch và trả về dưới 500ms, kể cả khi dịch song song sang nhiều ngôn ngữ cùng lúc nhờ xử lý bất đồng bộ.",
      },
      {
        question: "Một phòng dịch hỗ trợ tối đa bao nhiêu người nghe?",
        answer:
          "Tối đa 1.000 người nghe mỗi phòng, nhờ cơ chế fan-out qua AWS AppSync Events thay vì gửi riêng từng kết nối.",
      },
      {
        question: "Nếu mất kết nối giữa chừng thì phụ đề có bị mất không?",
        answer:
          "Không. Âm thanh được đệm 10 giây trên Redis và có cơ chế chuyển giao êm (graceful handover) khi máy chủ cần khởi động lại, đảm bảo không mất câu đang nói dở.",
      },
    ],
  },
  {
    id: "billing",
    title: "Credit & thanh toán",
    items: [
      {
        question: "1 Credit tương đương bao nhiêu tiền?",
        answer: "1 USD = 100 Credit. Mọi tính năng trong hệ thống được quy đổi và trừ theo đơn vị Credit.",
      },
      {
        question: "Ví Credit trừ theo thứ tự nào?",
        answer:
          "Ví có 3 ngăn và trừ theo thứ tự ưu tiên: Promo Credits (có hạn dùng) trước, rồi đến Plan Credits (reset cuối chu kỳ gói tháng), cuối cùng là Top-up Credits (không hết hạn).",
      },
      {
        question: "Nếu nhà cung cấp AI bị lỗi trong lúc tôi đang dùng thì có bị trừ Credit không?",
        answer:
          "Không. Mọi khung âm thanh hoặc ký tự phát sinh lỗi 5xx từ phía nhà cung cấp AI đều được miễn phí hoàn toàn (0 Cr).",
      },
      {
        question: "Tôi có thể thanh toán bằng những kênh nào?",
        answer: "Hệ thống hỗ trợ thanh toán qua Stripe (thẻ quốc tế) hoặc VietQR.",
      },
    ],
  },
  {
    id: "roles",
    title: "Quyền Host & Listener",
    items: [
      {
        question: "Host và Listener khác nhau như thế nào?",
        answer:
          "Host là người tạo phòng, trả phí sử dụng và điều khiển cài đặt phòng. Listener tham gia qua đường dẫn hoặc mã phòng, không bị tính phí cá nhân và chỉ nhận phụ đề/âm thanh theo cấu hình mà Host cho phép.",
      },
      {
        question: "Listener có tải được biên bản cuộc họp không?",
        answer: "Chỉ khi Host chủ động bật tùy chọn cho phép tải xuống cho phòng đó.",
      },
    ],
  },
  {
    id: "transcripts",
    title: "Biên bản & tóm tắt AI",
    items: [
      {
        question: "Biên bản dịch được lưu trong bao lâu?",
        answer:
          "Thời hạn lưu phụ thuộc vào gói dịch vụ tại thời điểm kết thúc phòng: FREE 7 ngày, PRO 30 ngày, BUSINESS 90 ngày, ENTERPRISE 365 ngày.",
      },
      {
        question: "Ai được quyền tạo tóm tắt AI cho cuộc họp?",
        answer:
          "Chỉ Host mới có thể bấm tạo tóm tắt AI. Nếu phòng đã có bản tóm tắt lưu sẵn, bạn xem lại hoàn toàn miễn phí; nếu chưa có, hệ thống sẽ tạo mới và trừ Credit một lần.",
      },
      {
        question: "Biên bản xuất ra ở định dạng nào?",
        answer: "Biên bản có thể xuất dưới dạng .txt, .srt, .vtt, .csv kèm bản tóm tắt AI.",
      },
    ],
  },
  {
    id: "security",
    title: "Bảo mật & quyền riêng tư",
    items: [
      {
        question: "Âm thanh và phụ đề truyền đi có được mã hóa không?",
        answer: "Có. Mọi kết nối truyền tải qua HTTPS/WSS (TLS) trong toàn bộ phiên dịch.",
      },
      {
        question: "File giọng đọc AI (TTS) được lưu trong bao lâu?",
        answer: "Tối đa 24 giờ trên Amazon S3, sau đó tự động xóa vĩnh viễn.",
      },
      {
        question: "Dữ liệu của tôi được xử lý ở khu vực nào?",
        answer:
          "Dữ liệu được xử lý tại AWS vùng Singapore (ap-southeast-1) và Azure AI Speech vùng southeastasia cho giọng đọc tiếng Việt, Thái, Indonesia.",
      },
    ],
  },
];
