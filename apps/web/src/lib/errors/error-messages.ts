import {
  ERROR_CODES,
  WS_CONTROL_EVENTS,
  WS_CONTROL_REASONS,
  type ErrorCode,
} from "./error-codes";

export type ErrorDetails = Record<string, unknown> | unknown[] | undefined;
export type ErrorMessageFormatter = string | ((details?: Record<string, unknown>) => string);

function asDetailsRecord(details: ErrorDetails): Record<string, unknown> | undefined {
  if (typeof details === "object" && details !== null && !Array.isArray(details)) {
    return details;
  }
  return undefined;
}

function readPositiveNumber(details: Record<string, unknown> | undefined, key: string): number | null {
  const value = details?.[key];
  if (typeof value === "number" && Number.isFinite(value) && value > 0) {
    return value;
  }
  return null;
}

function readNonEmptyString(details: Record<string, unknown> | undefined, key: string): string | null {
  const value = details?.[key];
  if (typeof value === "string" && value.trim().length > 0) {
    return value.trim();
  }
  return null;
}

export function readRetryAfterSeconds(details: ErrorDetails): number | null {
  const value = readPositiveNumber(asDetailsRecord(details), "retryAfter");
  return value !== null ? Math.ceil(value) : null;
}

export function formatRetryAfterVi(seconds: number): string {
  const totalSeconds = Math.max(1, Math.ceil(seconds));
  if (totalSeconds < 60) {
    return `${totalSeconds} giây`;
  }
  const minutes = Math.floor(totalSeconds / 60);
  const remainingSeconds = totalSeconds % 60;
  if (remainingSeconds === 0) {
    return `${minutes} phút`;
  }
  return `${minutes} phút ${remainingSeconds} giây`;
}

export const ERROR_MESSAGES_VI: Record<ErrorCode, ErrorMessageFormatter> = {
  // Base / generic fallbacks
  [ERROR_CODES.BAD_REQUEST]: "Yêu cầu không hợp lệ. Vui lòng kiểm tra lại thông tin.",
  [ERROR_CODES.VALIDATION_ERROR]: "Dữ liệu nhập vào chưa hợp lệ. Vui lòng kiểm tra lại.",
  [ERROR_CODES.UNAUTHORIZED]: "Phiên đăng nhập không hợp lệ hoặc đã hết hạn.",
  [ERROR_CODES.FORBIDDEN]: "Bạn không có quyền thực hiện thao tác này.",
  [ERROR_CODES.NOT_FOUND]: "Không tìm thấy tài nguyên được yêu cầu.",
  [ERROR_CODES.GONE]: "Tài nguyên này không còn khả dụng.",
  [ERROR_CODES.RESOURCE_CONFLICT]: "Dữ liệu bị xung đột hoặc đã tồn tại.",
  [ERROR_CODES.INSUFFICIENT_FUNDS]: "Số dư ví Credit không đủ để thực hiện thao tác này.",
  [ERROR_CODES.RATE_LIMIT_EXCEEDED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Bạn đã yêu cầu quá số lần cho phép. Vui lòng thử lại sau ${formatRetryAfterVi(retryAfter)}.`
      : "Bạn đã yêu cầu quá số lần cho phép. Vui lòng thử lại sau ít phút.";
  },
  [ERROR_CODES.BAD_GATEWAY]: "Dịch vụ kết nối tạm thời gián đoạn. Vui lòng thử lại sau.",
  [ERROR_CODES.SERVICE_UNAVAILABLE]: "Hệ thống tạm thời bận. Vui lòng thử lại sau ít phút.",
  [ERROR_CODES.INTERNAL_SERVER_ERROR]: "Đã xảy ra lỗi hệ thống. Vui lòng thử lại sau.",

  // Auth
  [ERROR_CODES.EMAIL_ALREADY_REGISTERED]:
    "Email này đã được đăng ký. Vui lòng đăng nhập hoặc dùng email khác.",
  [ERROR_CODES.USER_ALREADY_CONFIRMED]:
    "Tài khoản này đã được kích hoạt trước đó. Bạn có thể đăng nhập ngay.",
  [ERROR_CODES.PASSWORD_RESET_NOT_ELIGIBLE]:
    "Tài khoản hiện không đủ điều kiện đặt lại mật khẩu.",
  [ERROR_CODES.COGNITO_USER_NOT_FOUND]: "Email chưa được đăng ký trên hệ thống.",
  [ERROR_CODES.INVALID_CONFIRMATION_CODE]: "Mã OTP xác thực không đúng hoặc đã hết hạn.",
  [ERROR_CODES.INVALID_RESET_CODE]: "Mã OTP đặt lại mật khẩu không đúng hoặc đã hết hạn.",
  [ERROR_CODES.ACCOUNT_RE_REGISTRATION_COOLDOWN]:
    "Không thể đăng ký với địa chỉ email này vào lúc này. Vui lòng thử lại sau.",
  [ERROR_CODES.ACCOUNT_SUSPENDED]:
    "Tài khoản của bạn đã bị tạm khóa. Vui lòng liên hệ hỗ trợ.",
  [ERROR_CODES.ACCOUNT_NOT_ACTIVE]: "Tài khoản chưa ở trạng thái hoạt động.",
  [ERROR_CODES.ACCOUNT_NOT_ACTIVE_OR_SUSPENDED]:
    "Tài khoản không hoạt động hoặc đang bị tạm khóa.",
  [ERROR_CODES.INVALID_CREDENTIALS]: "Email hoặc mật khẩu không chính xác.",
  [ERROR_CODES.USER_NOT_CONFIRMED]:
    "Tài khoản chưa được xác thực OTP. Vui lòng kiểm tra email để kích hoạt.",
  [ERROR_CODES.PASSWORD_RESET_REQUIRED]:
    "Bạn cần đặt lại mật khẩu trước khi đăng nhập.",
  [ERROR_CODES.INVALID_REFRESH_TOKEN]:
    "Phiên đăng nhập đã hết hạn hoặc bị thu hồi. Vui lòng đăng nhập lại.",
  [ERROR_CODES.INVALID_ACCESS_TOKEN]:
    "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.",
  [ERROR_CODES.CHALLENGE_REQUIRED]:
    "Tài khoản yêu cầu bước xác thực bổ sung chưa được hỗ trợ.",
  [ERROR_CODES.SESSION_INVALID]: "Phiên làm việc không hợp lệ. Vui lòng đăng nhập lại.",
  [ERROR_CODES.MISSING_BEARER_TOKEN]: "Thiếu thông tin xác thực. Vui lòng đăng nhập lại.",
  [ERROR_CODES.LISTENER_TOKEN_NOT_ALLOWED]:
    "Token người nghe không có quyền truy cập chức năng của Host.",
  [ERROR_CODES.TOKEN_MISSING_SUBJECT]: "Token xác thực không hợp lệ.",
  [ERROR_CODES.TOKEN_REVOKED]: "Phiên đăng nhập đã bị đăng xuất. Vui lòng đăng nhập lại.",
  [ERROR_CODES.USER_ACCOUNT_MISSING]: "Tài khoản không tồn tại hoặc đã bị xóa.",
  [ERROR_CODES.INCORRECT_CURRENT_PASSWORD]: "Mật khẩu hiện tại không chính xác.",
  [ERROR_CODES.DISPOSABLE_EMAIL_BLOCKED]:
    "Không hỗ trợ đăng ký bằng email dùng một lần. Vui lòng sử dụng email cá nhân hoặc email doanh nghiệp.",

  // Users
  [ERROR_CODES.USER_PROFILE_NOT_FOUND]: "Không tìm thấy hồ sơ người dùng.",
  [ERROR_CODES.USER_NOT_FOUND]: "Không tìm thấy tài khoản người dùng.",
  [ERROR_CODES.AVATAR_KEY_NOT_OWNED]: "Ảnh đại diện không thuộc tài khoản của bạn.",
  [ERROR_CODES.AVATAR_OBJECT_MISSING]:
    "Không tìm thấy tệp ảnh đại diện đã tải lên. Vui lòng thử lại.",
  [ERROR_CODES.ACCOUNT_HAS_ACTIVE_ROOMS]:
    "Không thể xóa tài khoản khi bạn vẫn còn phòng dịch đang hoạt động. Vui lòng kết thúc các phòng trước.",
  [ERROR_CODES.ACCOUNT_DELETION_SUBSCRIPTION_CANCEL_FAILED]:
    "Không thể hủy gói đăng ký trả phí nên tài khoản chưa được xóa. Vui lòng thử lại sau.",
  [ERROR_CODES.MOCK_STORAGE_ONLY_ENDPOINT]: "Chức năng tải lên cục bộ không khả dụng.",
  [ERROR_CODES.INVALID_MOCK_UPLOAD_KEY]: "Khóa tải lên không hợp lệ.",
  [ERROR_CODES.AVATAR_FILE_SIZE_INVALID]: "Ảnh đại diện phải có dung lượng tối đa 2 MB.",
  [ERROR_CODES.AVATAR_FILE_TYPE_INVALID]:
    "Ảnh đại diện phải có định dạng JPEG, PNG hoặc WebP.",

  // Rooms
  [ERROR_CODES.ROOM_CREATION_CONFLICT]:
    "Không thể cấp mã phòng duy nhất lúc này. Vui lòng thử lại.",
  [ERROR_CODES.ROOM_ACCESS_FORBIDDEN]: "Bạn không có quyền truy cập phòng dịch này.",
  [ERROR_CODES.LISTENER_NOT_AUTHORIZED_FOR_ROOM]:
    "Token tham gia không khớp với phòng dịch này.",
  [ERROR_CODES.ROOM_AUTHENTICATION_REQUIRED]:
    "Vui lòng đăng nhập hoặc nhập mã tham gia phòng.",
  [ERROR_CODES.UNSUPPORTED_QR_FORMAT]:
    "Định dạng mã QR không được hỗ trợ (chỉ dùng svg hoặc png).",
  [ERROR_CODES.ROOM_NOT_FOUND]: "Không tìm thấy phòng dịch hoặc mã phòng không đúng.",
  [ERROR_CODES.ROOM_ENDED]: "Phòng dịch này đã kết thúc.",
  [ERROR_CODES.PASSCODE_REQUIRED]: "Phòng dịch yêu cầu mật mã tham gia.",
  [ERROR_CODES.INVALID_PASSCODE]: "Mật mã phòng không chính xác.",
  [ERROR_CODES.ROOM_CAPACITY_EXCEEDED]: (details) => {
    const maxListeners = readPositiveNumber(details, "maxListeners");
    return maxListeners
      ? `Phòng dịch đã đạt giới hạn tối đa ${maxListeners} người nghe.`
      : "Phòng dịch đã đạt giới hạn số lượng người nghe.";
  },
  [ERROR_CODES.PASSCODE_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Bạn đã nhập sai mật mã quá nhiều lần. Vui lòng thử lại sau ${formatRetryAfterVi(retryAfter)}.`
      : "Bạn đã nhập sai mật mã quá nhiều lần. Vui lòng thử lại sau ít phút.";
  },
  [ERROR_CODES.ROOM_CONFIG_LOCKED]:
    "Không thể thay đổi cấu hình khi phiên dịch đã bắt đầu.",
  [ERROR_CODES.TARGET_LANGUAGE_INCLUDES_SOURCE]:
    "Ngôn ngữ đích không được trùng với ngôn ngữ nguồn.",
  [ERROR_CODES.ONE_ON_ONE_MODE_LANGUAGE_LIMIT]:
    "Chế độ hội thoại 1-1 chỉ hỗ trợ đúng 1 ngôn ngữ đích.",
  [ERROR_CODES.LISTENER_LANGUAGE_NOT_ENABLED]:
    "Ngôn ngữ bạn chọn chưa được bật trong phòng dịch này.",
  [ERROR_CODES.ROOM_ALREADY_ENDED_ACTION]: "Phòng dịch đã kết thúc.",
  [ERROR_CODES.INVALID_ROOM_STATE_TRANSITION]:
    "Không thể chuyển trạng thái phòng ở thời điểm hiện tại.",
  [ERROR_CODES.ROOM_DURATION_LIMIT_REACHED]:
    "Phiên dịch đã đạt thời lượng tối đa của gói dịch vụ.",
  [ERROR_CODES.ROOM_NOT_OWNED_BY_HOST]:
    "Chỉ chủ phòng (Host) mới có quyền thực hiện thao tác này.",
  [ERROR_CODES.WALLET_BALANCE_EXHAUSTED]:
    "Số dư ví Credit đã hết. Vui lòng nạp thêm Credit trước khi bắt đầu.",
  [ERROR_CODES.INSUFFICIENT_CREDITS_TO_RESUME]: (details) => {
    const required = readNonEmptyString(details, "requiredCredits");
    const available = readNonEmptyString(details, "availableCredits");
    if (required && available) {
      return `Số dư không đủ để tiếp tục phiên dịch (cần tối thiểu ${required} Cr, hiện có ${available} Cr).`;
    }
    return "Số dư ví Credit không đủ để tiếp tục phiên dịch. Vui lòng nạp thêm Credit.";
  },
  [ERROR_CODES.INSUFFICIENT_CREDITS_TO_OPEN_ROOM]: (details) => {
    const required = readNonEmptyString(details, "requiredCredits");
    const available = readNonEmptyString(details, "availableCredits");
    if (required && available) {
      return `Số dư không đủ để mở phòng dịch (cần tối thiểu ${required} Cr, hiện có ${available} Cr).`;
    }
    return "Số dư ví Credit không đủ để mở phòng dịch. Vui lòng nạp thêm Credit.";
  },

  // Billing & Subscriptions
  [ERROR_CODES.UPGRADE_REQUIRED]: (details) => {
    const requiredPlan = readNonEmptyString(details, "requiredPlan");
    return requiredPlan
      ? `Tính năng này yêu cầu nâng cấp lên gói ${requiredPlan} trở lên.`
      : "Tính năng này yêu cầu nâng cấp gói dịch vụ.";
  },
  [ERROR_CODES.WALLET_NOT_FOUND]: "Không tìm thấy ví Credit của tài khoản.",
  [ERROR_CODES.DUPLICATE_TRANSACTION]: "Giao dịch thanh toán này đã được xử lý trước đó.",
  [ERROR_CODES.INVALID_TOPUP_AMOUNT]: "Số tiền nạp phải lớn hơn 0.",
  [ERROR_CODES.NEGATIVE_USAGE_COST]: "Chi phí sử dụng không hợp lệ.",
  [ERROR_CODES.INVALID_OR_EXPIRED_PROMO_CODE]: "Mã khuyến mãi không hợp lệ hoặc đã hết hạn.",
  [ERROR_CODES.PROMO_CODE_REDEMPTION_LIMIT_REACHED]:
    "Mã khuyến mãi đã hết lượt sử dụng.",
  [ERROR_CODES.PROMO_CODE_ALREADY_REDEEMED]:
    "Bạn đã sử dụng mã khuyến mãi này trước đó.",
  [ERROR_CODES.PAYMENT_TRANSACTION_NOT_FOUND]: "Không tìm thấy giao dịch thanh toán.",
  [ERROR_CODES.RECEIPT_NOT_AVAILABLE]:
    "Biên lai chỉ khả dụng cho các giao dịch đã thanh toán thành công.",
  [ERROR_CODES.INVALID_REDIRECT_URL]: "Đường dẫn chuyển hướng thanh toán không hợp lệ.",
  [ERROR_CODES.REDIRECT_URL_ORIGIN_NOT_ALLOWED]:
    "Đường dẫn chuyển hướng thanh toán không được phép.",
  [ERROR_CODES.FREE_PLAN_CHECKOUT_NOT_ALLOWED]:
    "Không thể tạo phiên thanh toán cho gói miễn phí (FREE).",
  [ERROR_CODES.PLAN_NOT_FOUND]: "Không tìm thấy gói dịch vụ được yêu cầu.",
  [ERROR_CODES.ALREADY_SUBSCRIBED_TO_PLAN]: "Bạn đang sử dụng gói dịch vụ này.",
  [ERROR_CODES.PLAN_DOWNGRADE_REQUIRES_SCHEDULE]:
    "Gói thấp hơn chỉ áp dụng từ kỳ gia hạn tiếp theo. Vui lòng dùng nút Hạ gói để lên lịch.",
  [ERROR_CODES.PLAN_DOWNGRADE_NOT_AVAILABLE]:
    "Không thể thay đổi lịch hạ gói với trạng thái gói hiện tại.",
  [ERROR_CODES.PLAN_STRIPE_PRICE_NOT_CONFIGURED]:
    "Gói này tạm thời chưa hỗ trợ hạ gói. Vui lòng liên hệ hỗ trợ.",
  [ERROR_CODES.CREDIT_PACK_NOT_FOUND]: "Không tìm thấy gói nạp Credit được chọn.",
  [ERROR_CODES.WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED]:
    "Cấu hình thanh toán chưa hoàn tất. Vui lòng liên hệ hỗ trợ.",
  [ERROR_CODES.INVALID_WEBHOOK_PAYLOAD]: "Dữ liệu phản hồi thanh toán không hợp lệ.",
  [ERROR_CODES.MALFORMED_WEBHOOK_EVENT]: "Sự kiện thanh toán không đúng định dạng.",
  [ERROR_CODES.STRIPE_CUSTOMER_PROFILE_MISSING]:
    "Chưa có hồ sơ thanh toán. Vui lòng thêm thẻ trước.",
  [ERROR_CODES.PAYMENT_METHOD_NOT_OWNED]:
    "Phương thức thanh toán không thuộc tài khoản của bạn.",
  [ERROR_CODES.PAYMENT_METHOD_NOT_FOUND]: "Không tìm thấy phương thức thanh toán.",
  [ERROR_CODES.AUTO_TOPUP_PAYMENT_METHOD_REQUIRED]:
    "Vui lòng lưu thẻ thanh toán trước khi bật tính năng Tự động nạp Credit.",
  [ERROR_CODES.AUTO_TOPUP_THRESHOLD_REQUIRED]:
    "Vui lòng nhập ngưỡng Credit kích hoạt tự động nạp.",
  [ERROR_CODES.AUTO_TOPUP_PACK_CODE_REQUIRED]:
    "Vui lòng chọn gói Credit để tự động nạp.",
  [ERROR_CODES.FREE_PLAN_CANCELLATION_NOT_ALLOWED]:
    "Gói miễn phí (FREE) không cần hủy gia hạn.",
  [ERROR_CODES.SUBSCRIPTION_ALREADY_CANCELLED]: "Gói dịch vụ đã được hủy gia hạn trước đó.",
  [ERROR_CODES.DEFAULT_PLAN_NOT_CONFIGURED]: "Chưa cấu hình gói mặc định trên hệ thống.",
  [ERROR_CODES.INSUFFICIENT_WALLET_BALANCE]:
    "Số dư ví Credit không đủ để thực hiện giao dịch.",
  [ERROR_CODES.DELETED_HOST_SUBSCRIPTION_CANCEL_FAILED]:
    "Không thể hủy gói đăng ký của tài khoản đã xóa.",

  // WebSocket ERROR codes
  [ERROR_CODES.STT_STREAM_ERROR]:
    "Dịch vụ nhận dạng giọng nói tạm thời gián đoạn. Hệ thống đang kết nối lại.",
  [ERROR_CODES.AUDIO_BUFFER_UNAVAILABLE]:
    "Bộ đệm âm thanh tạm thời không khả dụng.",
  [ERROR_CODES.INVALID_AUDIO_FRAME]: "Gói dữ liệu âm thanh không hợp lệ.",
  [ERROR_CODES.INVALID_CONTROL_FRAME]: "Lệnh điều khiển phiên không hợp lệ.",
  [ERROR_CODES.FRAME_TOO_LARGE]: "Gói dữ liệu âm thanh vượt quá kích thước cho phép.",
  [ERROR_CODES.UNKNOWN_CONTROL_TYPE]: "Lệnh điều khiển không được hỗ trợ.",
  [ERROR_CODES.UNSUPPORTED_LANGUAGE]: "Ngôn ngữ được chọn chưa được hỗ trợ.",
};

/**
 * Translate a backend `error.code` (+ safe `details`) into a localized UI string.
 * Never returns raw English backend `error.message`; unknown codes fall back to `fallback`.
 */
export function translateErrorCode(
  code: string | undefined,
  details: ErrorDetails,
  fallback: string,
  locale: "vi" = "vi"
): string {
  void locale;
  if (!code || !Object.hasOwn(ERROR_MESSAGES_VI, code)) {
    return fallback;
  }
  const formatter = ERROR_MESSAGES_VI[code as ErrorCode];
  if (typeof formatter === "function") {
    return formatter(asDetailsRecord(details));
  }
  return formatter;
}

/**
 * Translate WebSocket control/error events (`ROOM_AUTO_PAUSED`, `GRACEFUL_DEGRADATION`,
 * `QUOTA_EXHAUSTED`, `ERROR`) to localized UI strings without trusting backend `message`.
 */
export function translateWsControlEvent(
  event: string,
  reason?: string,
  code?: string,
  fallback = "Đã xảy ra sự cố kết nối phiên dịch."
): string {
  if (event === WS_CONTROL_EVENTS.ROOM_AUTO_PAUSED) {
    return "Phòng họp đã tự động tạm dừng do không phát hiện tiếng nói trong 15 phút để bảo vệ số dư ví.";
  }
  if (event === WS_CONTROL_EVENTS.GRACEFUL_DEGRADATION) {
    return "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản.";
  }
  if (event === WS_CONTROL_EVENTS.QUOTA_EXHAUSTED) {
    if (reason === WS_CONTROL_REASONS.DURATION_LIMIT) {
      return "Phiên dịch gói FREE đã đạt giới hạn 15 phút và được đóng an toàn.";
    }
    return "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn.";
  }
  if (event === "ERROR") {
    return translateErrorCode(code, undefined, fallback);
  }
  return fallback;
}
