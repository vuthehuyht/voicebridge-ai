import { getCurrentLocale } from "../i18n/locale-store";
import type { Locale } from "../i18n/types";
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

export function formatRetryAfterEn(seconds: number): string {
  const totalSeconds = Math.max(1, Math.ceil(seconds));
  if (totalSeconds < 60) {
    return `${totalSeconds} ${totalSeconds === 1 ? "second" : "seconds"}`;
  }
  const minutes = Math.floor(totalSeconds / 60);
  const remainingSeconds = totalSeconds % 60;
  const minLabel = `${minutes} ${minutes === 1 ? "minute" : "minutes"}`;
  if (remainingSeconds === 0) {
    return minLabel;
  }
  const secLabel = `${remainingSeconds} ${remainingSeconds === 1 ? "second" : "seconds"}`;
  return `${minLabel} ${secLabel}`;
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
  [ERROR_CODES.COGNITO_USER_SUB_MISSING]:
    "Không tìm thấy thông tin định danh tài khoản trên hệ thống xác thực.",
  [ERROR_CODES.INVALID_ACCESS_TOKEN]:
    "Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Vui lòng đăng nhập lại.",
  [ERROR_CODES.INVALID_LISTENER_TOKEN]:
    "Phiên tham gia phòng nghe không hợp lệ hoặc đã hết hạn. Vui lòng tham gia lại.",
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
  [ERROR_CODES.TRANSCRIPT_ARCHIVE_MISSING]:
    "Không tìm thấy tệp biên bản trên hệ thống lưu trữ. Vui lòng thử lại sau.",
  [ERROR_CODES.TRANSCRIPT_NOT_FOUND]: "Phòng dịch này chưa có biên bản.",
  [ERROR_CODES.TRANSCRIPT_NOT_READY]:
    "Biên bản đang được xử lý. Vui lòng thử lại sau ít phút.",
  [ERROR_CODES.TRANSCRIPT_DELETED]: "Biên bản đã bị xóa hoặc đã hết hạn lưu trữ.",
  [ERROR_CODES.TRANSCRIPT_DOWNLOAD_NOT_ALLOWED]:
    "Chủ phòng chưa bật quyền tải biên bản cho người nghe.",
  [ERROR_CODES.TRANSCRIPT_LANGUAGE_NOT_AVAILABLE]:
    "Ngôn ngữ phụ đề yêu cầu không có trong phòng dịch này.",
  [ERROR_CODES.SUMMARY_NOT_FOUND]: "Phòng dịch này chưa có bản tóm tắt AI.",
  [ERROR_CODES.SUMMARY_IN_PROGRESS]:
    "Bản tóm tắt AI đang được tạo. Vui lòng đợi trong giây lát.",
  [ERROR_CODES.SUMMARY_TRANSCRIPT_EMPTY]:
    "Biên bản chưa có nội dung hội thoại để tạo bản tóm tắt AI.",
  [ERROR_CODES.SUMMARY_LANGUAGE_NOT_AVAILABLE]:
    "Ngôn ngữ yêu cầu không có trong bản tóm tắt AI này.",
  [ERROR_CODES.SUMMARY_GENERATION_FAILED]:
    "Không thể tạo bản tóm tắt AI lúc này. Bạn chưa bị trừ Credit, vui lòng thử lại.",
  [ERROR_CODES.ROOM_NOT_ENDED]:
    "Chỉ có thể tạo link chia sẻ sau khi phòng dịch đã kết thúc.",
  [ERROR_CODES.SHARE_LINK_NOT_FOUND]: "Link chia sẻ không tồn tại hoặc đã hết hạn.",
  [ERROR_CODES.SHARE_LINK_LIMIT_REACHED]: (details) => {
    const limit = readPositiveNumber(details, "limit");
    return limit
      ? `Mỗi phòng chỉ được tạo tối đa ${limit} link chia sẻ đang hoạt động.`
      : "Đã đạt giới hạn số lượng link chia sẻ đang hoạt động cho phòng này.";
  },
  [ERROR_CODES.SHARE_LINK_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Bạn đã mở quá nhiều lần. Vui lòng thử lại sau ${formatRetryAfterVi(retryAfter)}.`
      : "Bạn đã mở quá nhiều lần. Vui lòng thử lại sau ít phút.";
  },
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
  [ERROR_CODES.PROMO_CODE_TYPE_MISMATCH]:
    "Mã khuyến mãi này không dùng được cho phương thức này.",
  [ERROR_CODES.PROMO_CODE_NOT_APPLICABLE]:
    "Mã khuyến mãi không áp dụng cho gói hoặc cổng thanh toán đã chọn.",
  [ERROR_CODES.PROMO_CODE_MIN_AMOUNT_NOT_MET]:
    "Giá trị đơn hàng chưa đạt mức tối thiểu để áp dụng mã.",
  [ERROR_CODES.PROMO_CODE_BELOW_STRIPE_MINIMUM]:
    "Số tiền sau giảm thấp hơn mức thanh toán tối thiểu $0.50 của Stripe.",
  [ERROR_CODES.PROMO_CODE_CHECKOUT_PENDING]:
    "Bạn đang có một phiên thanh toán chưa hoàn tất sử dụng mã này.",
  [ERROR_CODES.PROMO_CODE_STRIPE_SYNC_FAILED]:
    "Không thể đồng bộ mã khuyến mãi với Stripe. Vui lòng thử lại.",
  [ERROR_CODES.PROMO_PREVIEW_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Bạn đã thử quá nhiều mã giảm giá. Vui lòng thử lại sau ${formatRetryAfterVi(retryAfter)}.`
      : "Bạn đã thử quá nhiều mã giảm giá. Vui lòng thử lại sau ít phút.";
  },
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
  [ERROR_CODES.ROOM_NOT_ACTIVE]: "Phòng không ở trạng thái hoạt động nên chưa thể đồng bộ audio bị gián đoạn.",
  [ERROR_CODES.BACKFILL_ALREADY_ACTIVE]: "Đang có một lượt đồng bộ audio bị gián đoạn khác.",
  [ERROR_CODES.BACKFILL_NOT_ACTIVE]: "Không có lượt đồng bộ audio bị gián đoạn nào đang chạy.",
  [ERROR_CODES.INVALID_BACKFILL_START]: "Yêu cầu đồng bộ audio bị gián đoạn không hợp lệ.",
  [ERROR_CODES.BACKFILL_ID_MISMATCH]: "Lượt đồng bộ audio bị gián đoạn không khớp.",
  [ERROR_CODES.BACKFILL_OUT_OF_RANGE]: "Đoạn audio cần đồng bộ nằm ngoài khoảng mất kết nối.",
  [ERROR_CODES.BACKFILL_FRAME_LIMIT]: "Số gói audio đồng bộ vượt quá số đã khai báo.",
  [ERROR_CODES.BACKFILL_BUDGET_EXHAUSTED]: "Đã đồng bộ tối đa lượng audio cho lần mất kết nối này.",

  // System Admin Portal
  [ERROR_CODES.ADMIN_ACCESS_REQUIRED]:
    "Bạn cần quyền quản trị viên hệ thống (ADMIN) để truy cập mục này.",
  [ERROR_CODES.AUDIT_REASON_REQUIRED]:
    "Vui lòng nhập lý do thao tác hợp lệ (3–1000 ký tự) để lưu nhật ký kiểm toán.",
  [ERROR_CODES.INVALID_ADMIN_DATE_RANGE]:
    "Khoảng thời gian báo cáo không hợp lệ. Vui lòng chọn ngày bắt đầu nhỏ hơn ngày kết thúc (tối đa 366 ngày).",
  [ERROR_CODES.ADMIN_SELF_ACTION_FORBIDDEN]:
    "Quản trị viên không thể thực hiện thao tác khóa trên chính tài khoản của mình.",
  [ERROR_CODES.ADMIN_INVALID_STATUS_TRANSITION]:
    "Không thể chuyển đổi trạng thái cho tài khoản này (ví dụ tài khoản đã xóa).",
  [ERROR_CODES.ADMIN_INSUFFICIENT_BUCKET_BALANCE]:
    "Số dư trong ngăn Credit đã chọn không đủ để trừ.",
  [ERROR_CODES.ADMIN_TRANSCRIPT_NOT_FAILED]:
    "Chỉ có thể thử xuất lại biên bản khi trạng thái xuất đang là FAILED.",
  [ERROR_CODES.TRANSACTION_NOT_RECONCILABLE]:
    "Chỉ có thể khớp tay giao dịch VietQR đang ở trạng thái PENDING hoặc EXPIRED.",
  [ERROR_CODES.TRANSACTION_NOT_REFUNDABLE]:
    "Chỉ có thể hoàn tiền giao dịch Stripe/VietQR đã thanh toán thành công.",
  [ERROR_CODES.STRIPE_REFUND_REFERENCE_MISSING]:
    "Giao dịch Stripe thiếu mã tham chiếu thanh toán để hoàn tiền.",
  [ERROR_CODES.STRIPE_REFUND_FAILED]:
    "Yêu cầu hoàn tiền trên Stripe thất bại. Vui lòng thử lại hoặc kiểm tra Stripe Dashboard.",
  [ERROR_CODES.PROMO_CODE_NOT_FOUND]: "Không tìm thấy mã khuyến mãi.",
  [ERROR_CODES.PROMO_CODE_ALREADY_EXISTS]: "Mã khuyến mãi này đã tồn tại.",
  [ERROR_CODES.PROMO_MAX_REDEMPTIONS_BELOW_USED]:
    "Giới hạn lượt đổi không được nhỏ hơn số lượt đã sử dụng.",
  [ERROR_CODES.DELETED_ACCOUNT_COOLDOWN_NOT_FOUND]:
    "Không tìm thấy bản ghi thời gian chờ đăng ký lại của tài khoản đã xóa.",
};

export const ERROR_MESSAGES_EN: Record<ErrorCode, ErrorMessageFormatter> = {
  // Base / generic fallbacks
  [ERROR_CODES.BAD_REQUEST]: "Invalid request. Please check your input.",
  [ERROR_CODES.VALIDATION_ERROR]: "Please check the highlighted fields and try again.",
  [ERROR_CODES.UNAUTHORIZED]: "Your session is invalid or has expired.",
  [ERROR_CODES.FORBIDDEN]: "You do not have permission to perform this action.",
  [ERROR_CODES.NOT_FOUND]: "The requested resource was not found.",
  [ERROR_CODES.GONE]: "This resource is no longer available.",
  [ERROR_CODES.RESOURCE_CONFLICT]: "A conflict occurred or the resource already exists.",
  [ERROR_CODES.INSUFFICIENT_FUNDS]: "Insufficient credit balance for this operation.",
  [ERROR_CODES.RATE_LIMIT_EXCEEDED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Too many requests. Please try again in ${formatRetryAfterEn(retryAfter)}.`
      : "Too many requests. Please try again in a few minutes.";
  },
  [ERROR_CODES.BAD_GATEWAY]: "A downstream service is temporarily unavailable. Please try again.",
  [ERROR_CODES.SERVICE_UNAVAILABLE]: "Service is temporarily busy. Please try again shortly.",
  [ERROR_CODES.INTERNAL_SERVER_ERROR]: "An unexpected server error occurred. Please try again later.",

  // Auth
  [ERROR_CODES.EMAIL_ALREADY_REGISTERED]:
    "This email is already registered. Please sign in or use another email.",
  [ERROR_CODES.USER_ALREADY_CONFIRMED]:
    "This account is already verified. You can sign in now.",
  [ERROR_CODES.PASSWORD_RESET_NOT_ELIGIBLE]:
    "This account is not eligible for password reset right now.",
  [ERROR_CODES.COGNITO_USER_NOT_FOUND]: "No account is registered with this email.",
  [ERROR_CODES.INVALID_CONFIRMATION_CODE]: "The verification OTP code is invalid or expired.",
  [ERROR_CODES.INVALID_RESET_CODE]: "The password reset OTP code is invalid or expired.",
  [ERROR_CODES.ACCOUNT_RE_REGISTRATION_COOLDOWN]:
    "Unable to register with this email address right now. Please try again later.",
  [ERROR_CODES.ACCOUNT_SUSPENDED]:
    "Your account has been suspended. Please contact support.",
  [ERROR_CODES.ACCOUNT_NOT_ACTIVE]: "Your account is not active yet.",
  [ERROR_CODES.ACCOUNT_NOT_ACTIVE_OR_SUSPENDED]:
    "Your account is inactive or suspended.",
  [ERROR_CODES.INVALID_CREDENTIALS]: "Incorrect email or password.",
  [ERROR_CODES.USER_NOT_CONFIRMED]:
    "Your account is not verified yet. Please enter your OTP code.",
  [ERROR_CODES.PASSWORD_RESET_REQUIRED]:
    "You must reset your password before signing in.",
  [ERROR_CODES.INVALID_REFRESH_TOKEN]:
    "Your session has expired or been revoked. Please sign in again.",
  [ERROR_CODES.COGNITO_USER_SUB_MISSING]:
    "Account identifier is missing from the authentication provider.",
  [ERROR_CODES.INVALID_ACCESS_TOKEN]:
    "Your session is invalid or expired. Please sign in again.",
  [ERROR_CODES.INVALID_LISTENER_TOKEN]:
    "Your listener session is invalid or expired. Please rejoin the room.",
  [ERROR_CODES.CHALLENGE_REQUIRED]:
    "Additional authentication step is required and not supported.",
  [ERROR_CODES.SESSION_INVALID]: "Your session is invalid. Please sign in again.",
  [ERROR_CODES.MISSING_BEARER_TOKEN]: "Authentication required. Please sign in again.",
  [ERROR_CODES.LISTENER_TOKEN_NOT_ALLOWED]:
    "Listener tokens cannot access Host endpoints.",
  [ERROR_CODES.TOKEN_MISSING_SUBJECT]: "Invalid authentication token.",
  [ERROR_CODES.TOKEN_REVOKED]: "Your session was signed out. Please sign in again.",
  [ERROR_CODES.USER_ACCOUNT_MISSING]: "Account does not exist or has been removed.",
  [ERROR_CODES.INCORRECT_CURRENT_PASSWORD]: "Current password is incorrect.",
  [ERROR_CODES.DISPOSABLE_EMAIL_BLOCKED]:
    "Disposable email addresses are not supported. Please use a personal or work email.",

  // Users
  [ERROR_CODES.USER_PROFILE_NOT_FOUND]: "User profile not found.",
  [ERROR_CODES.USER_NOT_FOUND]: "User account not found.",
  [ERROR_CODES.AVATAR_KEY_NOT_OWNED]: "This avatar does not belong to your account.",
  [ERROR_CODES.AVATAR_OBJECT_MISSING]:
    "Uploaded avatar file was not found. Please try again.",
  [ERROR_CODES.ACCOUNT_HAS_ACTIVE_ROOMS]:
    "Cannot delete your account while you have active translation rooms. Please end them first.",
  [ERROR_CODES.ACCOUNT_DELETION_SUBSCRIPTION_CANCEL_FAILED]:
    "Could not cancel your paid subscription, so your account was not deleted. Please try again shortly.",
  [ERROR_CODES.MOCK_STORAGE_ONLY_ENDPOINT]: "Local upload endpoint is unavailable.",
  [ERROR_CODES.INVALID_MOCK_UPLOAD_KEY]: "Invalid upload key.",
  [ERROR_CODES.AVATAR_FILE_SIZE_INVALID]: "Avatar image must be 2 MB or smaller.",
  [ERROR_CODES.AVATAR_FILE_TYPE_INVALID]:
    "Avatar image must be JPEG, PNG, or WebP.",

  // Rooms
  [ERROR_CODES.ROOM_CREATION_CONFLICT]:
    "Could not allocate a unique room code. Please try again.",
  [ERROR_CODES.ROOM_ACCESS_FORBIDDEN]: "You do not have access to this room.",
  [ERROR_CODES.LISTENER_NOT_AUTHORIZED_FOR_ROOM]:
    "Your join token is not valid for this room.",
  [ERROR_CODES.ROOM_AUTHENTICATION_REQUIRED]:
    "Please sign in or enter the room join code.",
  [ERROR_CODES.UNSUPPORTED_QR_FORMAT]:
    "Unsupported QR format (only svg or png are supported).",
  [ERROR_CODES.ROOM_NOT_FOUND]: "Room not found or invalid room code.",
  [ERROR_CODES.ROOM_ENDED]: "This translation room has already ended.",
  [ERROR_CODES.PASSCODE_REQUIRED]: "This room requires a passcode.",
  [ERROR_CODES.INVALID_PASSCODE]: "Incorrect room passcode.",
  [ERROR_CODES.ROOM_CAPACITY_EXCEEDED]: (details) => {
    const maxListeners = readPositiveNumber(details, "maxListeners");
    return maxListeners
      ? `This room has reached its maximum capacity of ${maxListeners} listeners.`
      : "This room has reached its maximum listener capacity.";
  },
  [ERROR_CODES.PASSCODE_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Too many incorrect passcode attempts. Please try again in ${formatRetryAfterEn(retryAfter)}.`
      : "Too many incorrect passcode attempts. Please try again in a few minutes.";
  },
  [ERROR_CODES.ROOM_CONFIG_LOCKED]:
    "Room settings cannot be changed after the session has started.",
  [ERROR_CODES.TARGET_LANGUAGE_INCLUDES_SOURCE]:
    "Target languages cannot include the source language.",
  [ERROR_CODES.ONE_ON_ONE_MODE_LANGUAGE_LIMIT]:
    "1-on-1 mode supports exactly 1 target language.",
  [ERROR_CODES.LISTENER_LANGUAGE_NOT_ENABLED]:
    "The selected language is not enabled in this room.",
  [ERROR_CODES.ROOM_ALREADY_ENDED_ACTION]: "This room has already ended.",
  [ERROR_CODES.INVALID_ROOM_STATE_TRANSITION]:
    "Cannot perform this room state transition right now.",
  [ERROR_CODES.ROOM_DURATION_LIMIT_REACHED]:
    "This session has reached your plan's maximum duration limit.",
  [ERROR_CODES.ROOM_NOT_OWNED_BY_HOST]:
    "Only the room Host can perform this action.",
  [ERROR_CODES.WALLET_BALANCE_EXHAUSTED]:
    "Your credit balance is exhausted. Please top up credits before starting.",
  [ERROR_CODES.INSUFFICIENT_CREDITS_TO_RESUME]: (details) => {
    const required = readNonEmptyString(details, "requiredCredits");
    const available = readNonEmptyString(details, "availableCredits");
    if (required && available) {
      return `Insufficient credits to resume (minimum ${required} Cr required, ${available} Cr available).`;
    }
    return "Insufficient credits to resume this session. Please top up credits.";
  },
  [ERROR_CODES.INSUFFICIENT_CREDITS_TO_OPEN_ROOM]: (details) => {
    const required = readNonEmptyString(details, "requiredCredits");
    const available = readNonEmptyString(details, "availableCredits");
    if (required && available) {
      return `Insufficient credits to open a room (minimum ${required} Cr required, ${available} Cr available).`;
    }
    return "Insufficient credits to open a room. Please top up credits.";
  },

  // Billing & Subscriptions
  [ERROR_CODES.UPGRADE_REQUIRED]: (details) => {
    const requiredPlan = readNonEmptyString(details, "requiredPlan");
    return requiredPlan
      ? `This feature requires upgrading to the ${requiredPlan} plan or higher.`
      : "This feature requires a plan upgrade.";
  },
  [ERROR_CODES.WALLET_NOT_FOUND]: "Account credit wallet not found.",
  [ERROR_CODES.DUPLICATE_TRANSACTION]: "This payment transaction has already been processed.",
  [ERROR_CODES.INVALID_TOPUP_AMOUNT]: "Top-up amount must be greater than 0.",
  [ERROR_CODES.NEGATIVE_USAGE_COST]: "Invalid usage cost.",
  [ERROR_CODES.INVALID_OR_EXPIRED_PROMO_CODE]: "Promo code is invalid or expired.",
  [ERROR_CODES.PROMO_CODE_REDEMPTION_LIMIT_REACHED]:
    "This promo code has reached its redemption limit.",
  [ERROR_CODES.PROMO_CODE_ALREADY_REDEEMED]:
    "You have already redeemed this promo code.",
  [ERROR_CODES.PROMO_CODE_TYPE_MISMATCH]:
    "This promo code cannot be used in this redemption flow.",
  [ERROR_CODES.PROMO_CODE_NOT_APPLICABLE]:
    "This promo code does not apply to the selected item or payment provider.",
  [ERROR_CODES.PROMO_CODE_MIN_AMOUNT_NOT_MET]:
    "Order amount does not meet the minimum required for this promo code.",
  [ERROR_CODES.PROMO_CODE_BELOW_STRIPE_MINIMUM]:
    "The discounted amount is below Stripe's minimum charge of $0.50.",
  [ERROR_CODES.PROMO_CODE_CHECKOUT_PENDING]:
    "You already have a pending checkout using this promo code.",
  [ERROR_CODES.PROMO_CODE_STRIPE_SYNC_FAILED]:
    "Failed to sync promo code with Stripe. Please try again.",
  [ERROR_CODES.PROMO_PREVIEW_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Too many promo code checks. Please retry after ${retryAfter}s.`
      : "Too many promo code checks. Please retry shortly.";
  },
  [ERROR_CODES.PAYMENT_TRANSACTION_NOT_FOUND]: "Payment transaction not found.",
  [ERROR_CODES.RECEIPT_NOT_AVAILABLE]:
    "Receipts are only available for completed transactions.",
  [ERROR_CODES.INVALID_REDIRECT_URL]: "Invalid payment redirect URL.",
  [ERROR_CODES.REDIRECT_URL_ORIGIN_NOT_ALLOWED]:
    "Payment redirect URL origin is not allowed.",
  [ERROR_CODES.FREE_PLAN_CHECKOUT_NOT_ALLOWED]:
    "Cannot create a checkout session for the FREE plan.",
  [ERROR_CODES.PLAN_NOT_FOUND]: "Requested plan was not found.",
  [ERROR_CODES.ALREADY_SUBSCRIBED_TO_PLAN]: "You are already subscribed to this plan.",
  [ERROR_CODES.PLAN_DOWNGRADE_REQUIRES_SCHEDULE]:
    "A lower plan takes effect at the next renewal period. Please use the Downgrade button to schedule it.",
  [ERROR_CODES.PLAN_DOWNGRADE_NOT_AVAILABLE]:
    "Cannot schedule a plan downgrade for the current subscription state.",
  [ERROR_CODES.PLAN_STRIPE_PRICE_NOT_CONFIGURED]:
    "This plan does not support scheduled downgrades right now. Please contact support.",
  [ERROR_CODES.CREDIT_PACK_NOT_FOUND]: "Selected credit pack was not found.",
  [ERROR_CODES.WEBHOOK_SIGNING_SECRET_NOT_CONFIGURED]:
    "Payment configuration is incomplete. Please contact support.",
  [ERROR_CODES.INVALID_WEBHOOK_PAYLOAD]: "Invalid payment webhook payload.",
  [ERROR_CODES.MALFORMED_WEBHOOK_EVENT]: "Malformed payment event structure.",
  [ERROR_CODES.STRIPE_CUSTOMER_PROFILE_MISSING]:
    "No payment profile found. Please save a card first.",
  [ERROR_CODES.PAYMENT_METHOD_NOT_OWNED]:
    "This payment method does not belong to your account.",
  [ERROR_CODES.PAYMENT_METHOD_NOT_FOUND]: "Payment method not found.",
  [ERROR_CODES.AUTO_TOPUP_PAYMENT_METHOD_REQUIRED]:
    "Please save a payment card before enabling Auto Top-up.",
  [ERROR_CODES.AUTO_TOPUP_THRESHOLD_REQUIRED]:
    "Please enter a credit threshold to trigger Auto Top-up.",
  [ERROR_CODES.AUTO_TOPUP_PACK_CODE_REQUIRED]:
    "Please select a credit pack for Auto Top-up.",
  [ERROR_CODES.FREE_PLAN_CANCELLATION_NOT_ALLOWED]:
    "The FREE plan has no subscription to cancel.",
  [ERROR_CODES.SUBSCRIPTION_ALREADY_CANCELLED]: "This subscription is already cancelled.",
  [ERROR_CODES.DEFAULT_PLAN_NOT_CONFIGURED]: "Default plan is not configured.",
  [ERROR_CODES.INSUFFICIENT_WALLET_BALANCE]:
    "Insufficient credit balance for this transaction.",
  [ERROR_CODES.DELETED_HOST_SUBSCRIPTION_CANCEL_FAILED]:
    "Could not cancel the subscription for a deleted account.",
  [ERROR_CODES.TRANSCRIPT_ARCHIVE_MISSING]:
    "Transcript archive could not be found in storage. Please try again shortly.",
  [ERROR_CODES.TRANSCRIPT_NOT_FOUND]: "Transcript not found for this room.",
  [ERROR_CODES.TRANSCRIPT_NOT_READY]:
    "Transcript export is still in progress. Please try again shortly.",
  [ERROR_CODES.TRANSCRIPT_DELETED]: "This transcript has been deleted or has expired.",
  [ERROR_CODES.TRANSCRIPT_DOWNLOAD_NOT_ALLOWED]:
    "Transcript download is not enabled for listeners in this room.",
  [ERROR_CODES.TRANSCRIPT_LANGUAGE_NOT_AVAILABLE]:
    "Requested subtitle language is not available in this room.",
  [ERROR_CODES.SUMMARY_NOT_FOUND]: "AI summary has not been generated for this room yet.",
  [ERROR_CODES.SUMMARY_IN_PROGRESS]:
    "AI summary generation is already in progress. Please wait a moment.",
  [ERROR_CODES.SUMMARY_TRANSCRIPT_EMPTY]:
    "Transcript has no spoken content to summarize.",
  [ERROR_CODES.SUMMARY_LANGUAGE_NOT_AVAILABLE]:
    "Requested language is not available in this AI summary.",
  [ERROR_CODES.SUMMARY_GENERATION_FAILED]:
    "Could not generate AI summary right now. You were not charged; please try again.",
  [ERROR_CODES.ROOM_NOT_ENDED]:
    "Share links can only be created after the room has ended.",
  [ERROR_CODES.SHARE_LINK_NOT_FOUND]: "Share link not found or expired.",
  [ERROR_CODES.SHARE_LINK_LIMIT_REACHED]: (details) => {
    const limit = readPositiveNumber(details, "limit");
    return limit
      ? `Maximum of ${limit} active share links reached for this room.`
      : "Active share link limit reached for this room.";
  },
  [ERROR_CODES.SHARE_LINK_RATE_LIMITED]: (details) => {
    const retryAfter = readPositiveNumber(details, "retryAfter");
    return retryAfter
      ? `Too many requests. Please retry after ${retryAfter}s.`
      : "Too many requests. Please retry shortly.";
  },

  // WebSocket ERROR codes
  [ERROR_CODES.STT_STREAM_ERROR]:
    "Speech recognition service was interrupted. Reconnecting automatically.",
  [ERROR_CODES.AUDIO_BUFFER_UNAVAILABLE]:
    "Audio buffer is temporarily unavailable.",
  [ERROR_CODES.INVALID_AUDIO_FRAME]: "Invalid audio frame payload.",
  [ERROR_CODES.INVALID_CONTROL_FRAME]: "Invalid session control frame.",
  [ERROR_CODES.FRAME_TOO_LARGE]: "Audio frame exceeds maximum allowed size.",
  [ERROR_CODES.UNKNOWN_CONTROL_TYPE]: "Unsupported control command.",
  [ERROR_CODES.UNSUPPORTED_LANGUAGE]: "The selected language is not supported.",
  [ERROR_CODES.ROOM_NOT_ACTIVE]: "The room is not active, so missed audio cannot be synced yet.",
  [ERROR_CODES.BACKFILL_ALREADY_ACTIVE]: "Another missed-audio sync is already running.",
  [ERROR_CODES.BACKFILL_NOT_ACTIVE]: "No missed-audio sync is running.",
  [ERROR_CODES.INVALID_BACKFILL_START]: "Invalid missed-audio sync request.",
  [ERROR_CODES.BACKFILL_ID_MISMATCH]: "The missed-audio sync does not match the active one.",
  [ERROR_CODES.BACKFILL_OUT_OF_RANGE]: "The audio to sync is outside the disconnected period.",
  [ERROR_CODES.BACKFILL_FRAME_LIMIT]: "More audio frames were synced than declared.",
  [ERROR_CODES.BACKFILL_BUDGET_EXHAUSTED]: "The maximum amount of audio for this disconnection has been synced.",

  // System Admin Portal
  [ERROR_CODES.ADMIN_ACCESS_REQUIRED]:
    "System administrator privileges (ADMIN) are required to access this area.",
  [ERROR_CODES.AUDIT_REASON_REQUIRED]:
    "Please enter a valid audit reason (3–1000 characters) for this administrative action.",
  [ERROR_CODES.INVALID_ADMIN_DATE_RANGE]:
    "Invalid reporting date range. Start date must be earlier than end date (max 366 days).",
  [ERROR_CODES.ADMIN_SELF_ACTION_FORBIDDEN]:
    "Administrators cannot perform this status action on their own account.",
  [ERROR_CODES.ADMIN_INVALID_STATUS_TRANSITION]:
    "Cannot transition account status for this user (for example, deleted accounts).",
  [ERROR_CODES.ADMIN_INSUFFICIENT_BUCKET_BALANCE]:
    "Insufficient balance in the selected credit bucket for this deduction.",
  [ERROR_CODES.ADMIN_TRANSCRIPT_NOT_FAILED]:
    "Transcript export can only be retried when export status is FAILED.",
  [ERROR_CODES.TRANSACTION_NOT_RECONCILABLE]:
    "Only PENDING or EXPIRED VietQR transactions can be manually reconciled.",
  [ERROR_CODES.TRANSACTION_NOT_REFUNDABLE]:
    "Only SUCCEEDED Stripe or VietQR transactions can be refunded.",
  [ERROR_CODES.STRIPE_REFUND_REFERENCE_MISSING]:
    "Stripe payment reference is missing on this transaction.",
  [ERROR_CODES.STRIPE_REFUND_FAILED]:
    "Stripe refund could not be completed. Please retry or check Stripe Dashboard.",
  [ERROR_CODES.PROMO_CODE_NOT_FOUND]: "Promo code not found.",
  [ERROR_CODES.PROMO_CODE_ALREADY_EXISTS]: "A promo code with this code already exists.",
  [ERROR_CODES.PROMO_MAX_REDEMPTIONS_BELOW_USED]:
    "Max redemptions cannot be less than the current redemptions count.",
  [ERROR_CODES.DELETED_ACCOUNT_COOLDOWN_NOT_FOUND]:
    "Deleted account cooldown record not found.",
};

/**
 * Translate a backend `error.code` (+ safe `details`) into a localized UI string.
 * Never returns raw English backend `error.message`; unknown codes fall back to `fallback`.
 */
export function translateErrorCode(
  code: string | undefined,
  details: ErrorDetails,
  fallback: string,
  locale: Locale = getCurrentLocale()
): string {
  const dictionary = locale === "en" ? ERROR_MESSAGES_EN : ERROR_MESSAGES_VI;
  if (!code || !Object.hasOwn(dictionary, code)) {
    return fallback;
  }
  const formatter = dictionary[code as ErrorCode];
  if (typeof formatter === "function") {
    return formatter(asDetailsRecord(details));
  }
  return formatter;
}

/**
 * Translate WebSocket control/error events (`ROOM_AUTO_PAUSED`, `GRACEFUL_DEGRADATION`,
 * `QUOTA_EXHAUSTED`, `ERROR`) to localized UI strings without trusting backend `message`.
 */
const WS_CONTROL_MESSAGES_VI = {
  fallback: "Đã xảy ra sự cố kết nối phiên dịch.",
  autoPaused:
    "Phòng họp đã tự động tạm dừng do không phát hiện tiếng nói trong 15 phút để bảo vệ số dư ví.",
  gracefulDegradation:
    "Số dư Credit dưới 1 phút. Hệ thống tự động tạm tắt giọng nói TTS và giữ phụ đề văn bản.",
  quotaDurationLimit: "Phiên dịch gói FREE đã đạt giới hạn 15 phút và được đóng an toàn.",
  quotaExhausted: "Số dư Credit đã hết (0.00 Cr). Phòng họp đã được đóng an toàn.",
} as const;

const WS_CONTROL_MESSAGES_EN = {
  fallback: "A translation connection error occurred.",
  autoPaused: "Room auto-paused after 15 minutes of silence to protect your wallet balance.",
  gracefulDegradation:
    "Credit balance is below 1 minute. TTS audio paused; text subtitles remain active.",
  quotaDurationLimit: "FREE plan session reached the 15-minute limit and was closed safely.",
  quotaExhausted: "Credit balance exhausted (0.00 Cr). Room closed safely.",
} as const;

export function translateWsControlEvent(
  event: string,
  reason?: string,
  code?: string,
  fallback?: string,
  locale: Locale = getCurrentLocale()
): string {
  const dict = locale === "en" ? WS_CONTROL_MESSAGES_EN : WS_CONTROL_MESSAGES_VI;
  const resolvedFallback = fallback ?? dict.fallback;

  if (event === WS_CONTROL_EVENTS.ROOM_AUTO_PAUSED) {
    return dict.autoPaused;
  }
  if (event === WS_CONTROL_EVENTS.GRACEFUL_DEGRADATION) {
    return dict.gracefulDegradation;
  }
  if (event === WS_CONTROL_EVENTS.QUOTA_EXHAUSTED) {
    return reason === WS_CONTROL_REASONS.DURATION_LIMIT
      ? dict.quotaDurationLimit
      : dict.quotaExhausted;
  }
  if (event === "ERROR") {
    return translateErrorCode(code, undefined, resolvedFallback, locale);
  }
  return resolvedFallback;
}
