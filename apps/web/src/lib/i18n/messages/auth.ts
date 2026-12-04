import type { LocaleMessages } from "../types";

export type AuthMessageKey =
  | "hero.registerBadge"
  | "hero.loginBadge"
  | "hero.registerTitle"
  | "hero.loginTitle"
  | "hero.registerDesc"
  | "hero.loginDesc"
  | "hero.trialTitle"
  | "hero.trialBullet1"
  | "hero.trialBullet2"
  | "hero.trialBullet3"
  | "hero.sampleSourceTag"
  | "hero.sampleLine"
  | "hero.poweredBy"
  | "hero.metricLatency"
  | "hero.metricListeners"
  | "hero.metricIdleCost"
  | "sso.loginVerb"
  | "sso.registerVerb"
  | "sso.providerAria"
  | "passwordMeter.empty"
  | "passwordMeter.weak"
  | "passwordMeter.fair"
  | "passwordMeter.good"
  | "passwordMeter.strong"
  | "otp.digitAria"
  | "login.errEmailRequired"
  | "login.errEmailInvalid"
  | "login.errPasswordRequired"
  | "login.title"
  | "login.subtitle"
  | "login.ssoNotice"
  | "login.divider"
  | "login.emailLabel"
  | "login.passwordLabel"
  | "login.forgotPasswordLink"
  | "login.hidePasswordAria"
  | "login.showPasswordAria"
  | "login.rememberMe"
  | "login.submitBtn"
  | "login.noAccountPrefix"
  | "login.registerLink"
  | "login.bannerVerified"
  | "login.bannerReset"
  | "login.bannerDeleted"
  | "login.networkError"
  | "login.verifyOtpNowLink"
  | "login.loadingFallback"
  | "register.errFullNameRequired"
  | "register.errFullNameLength"
  | "register.errEmailRequired"
  | "register.errEmailInvalid"
  | "register.errPasswordRequired"
  | "register.errPasswordSpaces"
  | "register.errPasswordAscii"
  | "register.errPasswordMinLength"
  | "register.errPasswordComplexity"
  | "register.errConfirmRequired"
  | "register.errConfirmMismatch"
  | "register.errAgreeTerms"
  | "register.title"
  | "register.subtitle"
  | "register.ssoGoogleNotice"
  | "register.ssoAppleNotice"
  | "register.divider"
  | "register.fullNameLabel"
  | "register.fullNamePlaceholder"
  | "register.emailLabel"
  | "register.passwordLabel"
  | "register.passwordPlaceholder"
  | "register.hidePasswordAria"
  | "register.showPasswordAria"
  | "register.confirmPasswordLabel"
  | "register.confirmPasswordPlaceholder"
  | "register.hideConfirmPasswordAria"
  | "register.showConfirmPasswordAria"
  | "register.termsPrefix"
  | "register.termsLink"
  | "register.termsMiddle"
  | "register.privacyLink"
  | "register.termsSuffix"
  | "register.submitBtn"
  | "register.haveAccountPrefix"
  | "register.loginNowLink"
  | "register.networkError"
  | "verifyOtp.networkError"
  | "verifyOtp.errIncomplete"
  | "verifyOtp.resentSuccess"
  | "verifyOtp.rateLimitFallback"
  | "verifyOtp.successTitle"
  | "verifyOtp.successDesc"
  | "verifyOtp.loginNowBtn"
  | "verifyOtp.title"
  | "verifyOtp.subtitlePrefix"
  | "verifyOtp.emailFallback"
  | "verifyOtp.missingEmailAlert"
  | "verifyOtp.submitBtn"
  | "verifyOtp.notReceived"
  | "verifyOtp.resendCountdown"
  | "verifyOtp.resendBtn"
  | "verifyOtp.backToRegister"
  | "verifyOtp.loadingFallback"
  | "forgot.errEmailInvalid"
  | "forgot.networkError"
  | "forgot.errEmailRequired"
  | "forgot.backToLogin"
  | "forgot.title"
  | "forgot.subtitle"
  | "forgot.emailLabel"
  | "forgot.submitBtn"
  | "forgot.heroTitle"
  | "forgot.heroDesc"
  | "forgot.heroFooterPrefix"
  | "reset.errOtpIncomplete"
  | "reset.errPasswordRequired"
  | "reset.errPasswordSpaces"
  | "reset.errPasswordAscii"
  | "reset.errPasswordMinLength"
  | "reset.errPasswordComplexity"
  | "reset.errConfirmRequired"
  | "reset.errConfirmMismatch"
  | "reset.title"
  | "reset.subtitle"
  | "reset.otpLabel"
  | "reset.notReceived"
  | "reset.resendCountdown"
  | "reset.resendNowBtn"
  | "reset.newPasswordLabel"
  | "reset.newPasswordPlaceholder"
  | "reset.hideNewPasswordAria"
  | "reset.showNewPasswordAria"
  | "reset.confirmPasswordLabel"
  | "reset.confirmPasswordPlaceholder"
  | "reset.hideConfirmPasswordAria"
  | "reset.showConfirmPasswordAria"
  | "reset.submitBtn"
  | "reset.validationError"
  | "reset.networkError"
  | "reset.missingEmailError"
  | "reset.resentBanner"
  | "reset.rateLimitFallback"
  | "reset.heroTitle"
  | "reset.heroDescWithEmailPrefix"
  | "reset.heroDescWithEmailSuffix"
  | "reset.heroDescNoEmail"
  | "reset.heroFooterPrefix"
  | "reset.heroFooterMinutes"
  | "reset.missingEmailTitle"
  | "reset.missingEmailDesc"
  | "reset.backToForgotBtn"
  | "reset.loadingFallback";

export const authMessages: LocaleMessages<AuthMessageKey> = {
  vi: {
    "hero.registerBadge": "Tài khoản Host miễn phí",
    "hero.loginBadge": "AWS Realtime Speech Pipeline",
    "hero.registerTitle": "Bắt đầu tổ chức phiên dịch trong 30 giây",
    "hero.loginTitle": "Xóa bỏ rào cản ngôn ngữ với tốc độ dưới 500ms",
    "hero.registerDesc":
      "Tạo tài khoản để sở hữu phòng dịch riêng, hỗ trợ dịch song song 10 ngôn ngữ và nhận biên bản tóm tắt AI tự động từ Bedrock.",
    "hero.loginDesc":
      "Nền tảng truyền phát âm thanh nhị phân 16kHz kết hợp Amazon Transcribe, Translate và Polly Neural cho hội nghị quốc tế và webinar quy mô 1.000 người nghe.",
    "hero.trialTitle": "Tặng 10 phút dịch thử nghiệm miễn phí",
    "hero.trialBullet1": "Truyền phát âm thanh chuẩn PCM 16kHz",
    "hero.trialBullet2": "Hỗ trợ tối đa 1.000 người nghe cùng lúc",
    "hero.trialBullet3": "Không yêu cầu nhập thẻ tín dụng trước",
    "hero.sampleSourceTag": "[vi-VN]",
    "hero.sampleLine": "\"Chào mừng mọi người đến với phiên dịch tự động...\"",
    "hero.poweredBy": "Được hỗ trợ bởi AWS Transcribe & Bedrock",
    "hero.metricLatency": "Độ trễ đầu cuối",
    "hero.metricListeners": "Người nghe/phòng",
    "hero.metricIdleCost": "Không tốn phí khi chờ",

    "sso.loginVerb": "Đăng nhập",
    "sso.registerVerb": "Đăng ký",
    "sso.providerAria": "{verb} với {provider}",

    "passwordMeter.empty": "Chưa nhập mật khẩu",
    "passwordMeter.weak": "Mật khẩu yếu (tối thiểu 8 ký tự)",
    "passwordMeter.fair": "Mật khẩu trung bình (thêm số hoặc chữ hoa)",
    "passwordMeter.good": "Mật khẩu khá (thêm ký tự đặc biệt)",
    "passwordMeter.strong": "Mật khẩu mạnh (gồm chữ hoa, số và ký tự đặc biệt)",

    "otp.digitAria": "Mã OTP số {index}",

    "login.errEmailRequired": "Vui lòng nhập địa chỉ email",
    "login.errEmailInvalid": "Địa chỉ email không hợp lệ (ví dụ: name@example.com)",
    "login.errPasswordRequired": "Vui lòng nhập mật khẩu",
    "login.title": "Chào mừng trở lại",
    "login.subtitle": "Đăng nhập để quản lý phòng dịch và số dư ví",
    "login.ssoNotice": "Đăng nhập bằng Google / Apple SSO đang được phát triển và sẽ sớm ra mắt.",
    "login.divider": "Hoặc đăng nhập với email",
    "login.emailLabel": "Địa chỉ email",
    "login.passwordLabel": "Mật khẩu",
    "login.forgotPasswordLink": "Quên mật khẩu?",
    "login.hidePasswordAria": "Ẩn mật khẩu",
    "login.showPasswordAria": "Hiện mật khẩu",
    "login.rememberMe": "Ghi nhớ đăng nhập",
    "login.submitBtn": "Đăng nhập vào hệ thống",
    "login.noAccountPrefix": "Chưa có tài khoản Host?",
    "login.registerLink": "Đăng ký miễn phí",
    "login.bannerVerified": "Tài khoản của bạn đã được xác thực thành công. Vui lòng đăng nhập để tiếp tục.",
    "login.bannerReset": "Mật khẩu đã được đặt lại thành công. Vui lòng đăng nhập bằng mật khẩu mới.",
    "login.bannerDeleted":
      "Tài khoản của bạn đã được xóa và ẩn danh dữ liệu cá nhân. Bạn có thể đăng ký lại bằng email này sau 7 ngày (không bao gồm ưu đãi tài khoản mới).",
    "login.networkError": "Không thể kết nối đến máy chủ. Vui lòng kiểm tra lại kết nối mạng.",
    "login.verifyOtpNowLink": "Xác thực OTP ngay →",
    "login.loadingFallback": "Đang tải...",

    "register.errFullNameRequired": "Vui lòng nhập họ và tên của bạn",
    "register.errFullNameLength": "Họ và tên phải từ 2 đến 100 ký tự",
    "register.errEmailRequired": "Vui lòng nhập địa chỉ email",
    "register.errEmailInvalid": "Địa chỉ email không hợp lệ (ví dụ: name@example.com)",
    "register.errPasswordRequired": "Vui lòng nhập mật khẩu",
    "register.errPasswordSpaces": "Mật khẩu không được chứa khoảng trắng ở đầu hoặc cuối",
    "register.errPasswordAscii":
      "Mật khẩu chỉ được dùng ký tự không dấu (tắt bộ gõ tiếng Việt khi nhập)",
    "register.errPasswordMinLength": "Mật khẩu phải có ít nhất 8 ký tự",
    "register.errPasswordComplexity":
      "Mật khẩu cần gồm chữ hoa, chữ thường, chữ số và ký tự đặc biệt",
    "register.errConfirmRequired": "Vui lòng nhập lại mật khẩu",
    "register.errConfirmMismatch": "Mật khẩu xác nhận không khớp",
    "register.errAgreeTerms": "Bạn cần đồng ý với Điều khoản dịch vụ để tiếp tục",
    "register.title": "Tạo tài khoản mới",
    "register.subtitle": "Đăng ký nhanh với mạng xã hội hoặc email",
    "register.ssoGoogleNotice": "Đăng ký bằng Google sẽ sớm được hỗ trợ. Vui lòng dùng email.",
    "register.ssoAppleNotice": "Đăng ký bằng Apple sẽ sớm được hỗ trợ. Vui lòng dùng email.",
    "register.divider": "Hoặc tạo tài khoản email",
    "register.fullNameLabel": "Họ và tên",
    "register.fullNamePlaceholder": "Nguyễn Văn A",
    "register.emailLabel": "Địa chỉ email",
    "register.passwordLabel": "Mật khẩu",
    "register.passwordPlaceholder": "Tối thiểu 8 ký tự...",
    "register.hidePasswordAria": "Ẩn mật khẩu",
    "register.showPasswordAria": "Hiện mật khẩu",
    "register.confirmPasswordLabel": "Xác nhận mật khẩu",
    "register.confirmPasswordPlaceholder": "Nhập lại mật khẩu...",
    "register.hideConfirmPasswordAria": "Ẩn mật khẩu xác nhận",
    "register.showConfirmPasswordAria": "Hiện mật khẩu xác nhận",
    "register.termsPrefix": "Tôi đồng ý với",
    "register.termsLink": "Điều khoản dịch vụ",
    "register.termsMiddle": "và",
    "register.privacyLink": "Chính sách bảo mật",
    "register.termsSuffix": "của VoiceBridge AI.",
    "register.submitBtn": "Tạo tài khoản",
    "register.haveAccountPrefix": "Đã có tài khoản?",
    "register.loginNowLink": "Đăng nhập ngay",
    "register.networkError": "Không thể kết nối tới máy chủ. Vui lòng thử lại sau.",

    "verifyOtp.networkError": "Không thể kết nối tới máy chủ. Vui lòng thử lại.",
    "verifyOtp.errIncomplete": "Vui lòng nhập đủ 6 chữ số OTP.",
    "verifyOtp.resentSuccess": "Đã gửi lại mã OTP mới. Vui lòng kiểm tra hộp thư của bạn.",
    "verifyOtp.rateLimitFallback": "Vui lòng đợi {seconds} giây trước khi gửi lại mã.",
    "verifyOtp.successTitle": "Kích hoạt tài khoản thành công!",
    "verifyOtp.successDesc":
      "Tài khoản và ví Host của bạn đã sẵn sàng. Đang chuyển sang trang đăng nhập...",
    "verifyOtp.loginNowBtn": "Đăng nhập ngay",
    "verifyOtp.title": "Xác thực email của bạn",
    "verifyOtp.subtitlePrefix": "Chúng tôi đã gửi mã OTP gồm 6 chữ số tới",
    "verifyOtp.emailFallback": "email của bạn",
    "verifyOtp.missingEmailAlert":
      "Thiếu địa chỉ email xác thực. Vui lòng quay lại trang đăng ký để bắt đầu lại.",
    "verifyOtp.submitBtn": "Xác nhận OTP",
    "verifyOtp.notReceived": "Chưa nhận được mã?",
    "verifyOtp.resendCountdown": "Gửi lại mã sau {seconds}s",
    "verifyOtp.resendBtn": "Gửi lại mã OTP",
    "verifyOtp.backToRegister": "Quay lại trang đăng ký",
    "verifyOtp.loadingFallback": "Đang tải biểu mẫu xác thực...",

    "forgot.errEmailInvalid": "Địa chỉ email không hợp lệ (ví dụ: host@company.com)",
    "forgot.networkError": "Không thể kết nối tới máy chủ. Vui lòng thử lại.",
    "forgot.errEmailRequired": "Vui lòng nhập địa chỉ email đã đăng ký",
    "forgot.backToLogin": "Quay lại đăng nhập",
    "forgot.title": "Quên mật khẩu?",
    "forgot.subtitle":
      "Đừng lo lắng! Hãy nhập địa chỉ email tài khoản của bạn, chúng tôi sẽ gửi mã xác thực 6 số để bạn đặt lại mật khẩu mới.",
    "forgot.emailLabel": "Địa chỉ email đã đăng ký",
    "forgot.submitBtn": "Gửi mã xác thực qua email →",
    "forgot.heroTitle": "Bảo mật tài khoản Host",
    "forgot.heroDesc":
      "Hệ thống sử dụng dịch vụ xác thực chuẩn AWS Cognito. Mã bảo mật 6 số sẽ được gửi trực tiếp đến hòm thư đã đăng ký của bạn.",
    "forgot.heroFooterPrefix": "Cần trợ giúp khẩn cấp? Liên hệ:",

    "reset.errOtpIncomplete": "Vui lòng nhập đầy đủ mã OTP 6 số",
    "reset.errPasswordRequired": "Vui lòng nhập mật khẩu mới",
    "reset.errPasswordSpaces": "Mật khẩu không được chứa khoảng trắng ở đầu hoặc cuối",
    "reset.errPasswordAscii":
      "Mật khẩu chỉ được dùng ký tự không dấu (tắt bộ gõ tiếng Việt khi nhập)",
    "reset.errPasswordMinLength": "Mật khẩu phải có ít nhất 8 ký tự",
    "reset.errPasswordComplexity":
      "Mật khẩu phải gồm chữ hoa, chữ thường, chữ số và ký tự đặc biệt",
    "reset.errConfirmRequired": "Vui lòng nhập lại mật khẩu mới",
    "reset.errConfirmMismatch": "Mật khẩu xác nhận không khớp",
    "reset.title": "Đặt lại mật khẩu mới",
    "reset.subtitle": "Nhập mã OTP 6 số và thiết lập mật khẩu bảo vệ mới",
    "reset.otpLabel": "Mã xác thực OTP (6 số)",
    "reset.notReceived": "Chưa nhận được mã?",
    "reset.resendCountdown": "Gửi lại mã (sau {seconds}s)",
    "reset.resendNowBtn": "Gửi lại mã ngay",
    "reset.newPasswordLabel": "Mật khẩu mới",
    "reset.newPasswordPlaceholder": "Tối thiểu 8 ký tự...",
    "reset.hideNewPasswordAria": "Ẩn mật khẩu mới",
    "reset.showNewPasswordAria": "Hiện mật khẩu mới",
    "reset.confirmPasswordLabel": "Xác nhận lại mật khẩu mới",
    "reset.confirmPasswordPlaceholder": "Nhập lại mật khẩu...",
    "reset.hideConfirmPasswordAria": "Ẩn mật khẩu xác nhận",
    "reset.showConfirmPasswordAria": "Hiện mật khẩu xác nhận",
    "reset.submitBtn": "Lưu mật khẩu & đăng nhập ngay",
    "reset.validationError":
      "Mã OTP không đúng, đã hết hạn, hoặc mật khẩu mới chưa đạt chuẩn bảo mật.",
    "reset.networkError": "Không thể kết nối tới máy chủ. Vui lòng thử lại.",
    "reset.missingEmailError": "Thiếu địa chỉ email. Vui lòng yêu cầu lại mã OTP.",
    "reset.resentBanner": "Mã xác thực OTP mới đã được gửi đến hòm thư của bạn.",
    "reset.rateLimitFallback":
      "Bạn đã yêu cầu quá số lần cho phép. Vui lòng thử lại sau {seconds} giây.",
    "reset.heroTitle": "Kiểm tra hòm thư của bạn",
    "reset.heroDescWithEmailPrefix": "Chúng tôi đã gửi mã xác thực 6 số đến địa chỉ email",
    "reset.heroDescWithEmailSuffix": ". Vui lòng kiểm tra cả mục Spam nếu chưa thấy.",
    "reset.heroDescNoEmail":
      "Vui lòng nhập email tại trang Quên mật khẩu để nhận mã xác thực 6 số trước khi đặt lại mật khẩu mới.",
    "reset.heroFooterPrefix": "Mã xác thực có hiệu lực trong vòng",
    "reset.heroFooterMinutes": "15 phút",
    "reset.missingEmailTitle": "Thiếu thông tin email",
    "reset.missingEmailDesc":
      "Liên kết đặt lại mật khẩu không hợp lệ hoặc thiếu địa chỉ email. Vui lòng bắt đầu lại từ bước Quên mật khẩu.",
    "reset.backToForgotBtn": "Quay lại Quên mật khẩu",
    "reset.loadingFallback": "Đang tải trang xác thực...",
  },
  en: {
    "hero.registerBadge": "Free Host Account",
    "hero.loginBadge": "AWS Realtime Speech Pipeline",
    "hero.registerTitle": "Launch live translation in 30 seconds",
    "hero.loginTitle": "Break language barriers under 500ms",
    "hero.registerDesc":
      "Create an account to host dedicated translation rooms, support up to 10 target languages in parallel, and receive automated Bedrock AI summaries.",
    "hero.loginDesc":
      "16kHz binary audio streaming powered by Amazon Transcribe, Translate, and Polly Neural for global conferences and 1,000-listener webinars.",
    "hero.trialTitle": "10 free minutes of live translation",
    "hero.trialBullet1": "16kHz PCM binary audio streaming",
    "hero.trialBullet2": "Up to 1,000 concurrent listeners",
    "hero.trialBullet3": "No credit card required upfront",
    "hero.sampleSourceTag": "[en-US]",
    "hero.sampleLine": "\"Welcome everyone to the live translation session...\"",
    "hero.poweredBy": "Powered by AWS Transcribe & Bedrock",
    "hero.metricLatency": "End-to-end latency",
    "hero.metricListeners": "Listeners/room",
    "hero.metricIdleCost": "Zero idle cost",

    "sso.loginVerb": "Sign in",
    "sso.registerVerb": "Sign up",
    "sso.providerAria": "{verb} with {provider}",

    "passwordMeter.empty": "Enter a password",
    "passwordMeter.weak": "Weak password (minimum 8 characters)",
    "passwordMeter.fair": "Fair password (add a number or uppercase letter)",
    "passwordMeter.good": "Good password (add a special character)",
    "passwordMeter.strong": "Strong password (uppercase, number & special character)",

    "otp.digitAria": "OTP digit {index}",

    "login.errEmailRequired": "Please enter your email address",
    "login.errEmailInvalid": "Invalid email address (e.g. name@example.com)",
    "login.errPasswordRequired": "Please enter your password",
    "login.title": "Welcome back",
    "login.subtitle": "Sign in to manage translation rooms and wallet balance",
    "login.ssoNotice": "Google / Apple SSO sign-in is in development and coming soon.",
    "login.divider": "Or sign in with email",
    "login.emailLabel": "Email address",
    "login.passwordLabel": "Password",
    "login.forgotPasswordLink": "Forgot password?",
    "login.hidePasswordAria": "Hide password",
    "login.showPasswordAria": "Show password",
    "login.rememberMe": "Remember me",
    "login.submitBtn": "Sign in",
    "login.noAccountPrefix": "Don't have a Host account?",
    "login.registerLink": "Sign up for free",
    "login.bannerVerified": "Your account has been verified. Please sign in to continue.",
    "login.bannerReset": "Your password has been reset. Please sign in with your new password.",
    "login.bannerDeleted":
      "Your account has been deleted and personal data anonymized. You can re-register with this email after 7 days (new-user promo excluded).",
    "login.networkError": "Unable to reach the server. Please check your network connection.",
    "login.verifyOtpNowLink": "Verify OTP now →",
    "login.loadingFallback": "Loading...",

    "register.errFullNameRequired": "Please enter your full name",
    "register.errFullNameLength": "Full name must be between 2 and 100 characters",
    "register.errEmailRequired": "Please enter your email address",
    "register.errEmailInvalid": "Invalid email address (e.g. name@example.com)",
    "register.errPasswordRequired": "Please enter a password",
    "register.errPasswordSpaces": "Password must not start or end with spaces",
    "register.errPasswordAscii": "Password must use ASCII characters only",
    "register.errPasswordMinLength": "Password must be at least 8 characters",
    "register.errPasswordComplexity":
      "Password must include uppercase, lowercase, a number, and a special character",
    "register.errConfirmRequired": "Please confirm your password",
    "register.errConfirmMismatch": "Passwords do not match",
    "register.errAgreeTerms": "You must agree to the Terms of Service to continue",
    "register.title": "Create a new account",
    "register.subtitle": "Sign up quickly with social or email",
    "register.ssoGoogleNotice": "Google sign-up is coming soon. Please use email.",
    "register.ssoAppleNotice": "Apple sign-up is coming soon. Please use email.",
    "register.divider": "Or sign up with email",
    "register.fullNameLabel": "Full name",
    "register.fullNamePlaceholder": "Alex Nguyen",
    "register.emailLabel": "Email address",
    "register.passwordLabel": "Password",
    "register.passwordPlaceholder": "Minimum 8 characters...",
    "register.hidePasswordAria": "Hide password",
    "register.showPasswordAria": "Show password",
    "register.confirmPasswordLabel": "Confirm password",
    "register.confirmPasswordPlaceholder": "Re-enter password...",
    "register.hideConfirmPasswordAria": "Hide confirm password",
    "register.showConfirmPasswordAria": "Show confirm password",
    "register.termsPrefix": "I agree to the",
    "register.termsLink": "Terms of Service",
    "register.termsMiddle": "and",
    "register.privacyLink": "Privacy Policy",
    "register.termsSuffix": "of VoiceBridge AI.",
    "register.submitBtn": "Create account",
    "register.haveAccountPrefix": "Already have an account?",
    "register.loginNowLink": "Sign in now",
    "register.networkError": "Unable to reach the server. Please try again later.",

    "verifyOtp.networkError": "Unable to reach the server. Please try again.",
    "verifyOtp.errIncomplete": "Please enter all 6 OTP digits.",
    "verifyOtp.resentSuccess": "A new OTP code has been sent. Please check your inbox.",
    "verifyOtp.rateLimitFallback": "Please wait {seconds} seconds before resending.",
    "verifyOtp.successTitle": "Account activated!",
    "verifyOtp.successDesc":
      "Your Host account and wallet are ready. Redirecting to sign in...",
    "verifyOtp.loginNowBtn": "Sign in now",
    "verifyOtp.title": "Verify your email",
    "verifyOtp.subtitlePrefix": "We sent a 6-digit OTP code to",
    "verifyOtp.emailFallback": "your email",
    "verifyOtp.missingEmailAlert":
      "Verification email is missing. Please return to registration to start over.",
    "verifyOtp.submitBtn": "Confirm OTP",
    "verifyOtp.notReceived": "Didn't receive the code?",
    "verifyOtp.resendCountdown": "Resend in {seconds}s",
    "verifyOtp.resendBtn": "Resend OTP",
    "verifyOtp.backToRegister": "Back to registration",
    "verifyOtp.loadingFallback": "Loading verification form...",

    "forgot.errEmailInvalid": "Invalid email address (e.g. host@company.com)",
    "forgot.networkError": "Unable to reach the server. Please try again.",
    "forgot.errEmailRequired": "Please enter your registered email address",
    "forgot.backToLogin": "Back to sign in",
    "forgot.title": "Forgot password?",
    "forgot.subtitle":
      "No worries! Enter your account email address and we will send a 6-digit verification code to reset your password.",
    "forgot.emailLabel": "Registered email address",
    "forgot.submitBtn": "Send verification code via email →",
    "forgot.heroTitle": "Host Account Security",
    "forgot.heroDesc":
      "Protected by AWS Cognito authentication. A 6-digit security code will be sent directly to your registered inbox.",
    "forgot.heroFooterPrefix": "Need urgent help? Contact:",

    "reset.errOtpIncomplete": "Please enter the full 6-digit OTP code",
    "reset.errPasswordRequired": "Please enter a new password",
    "reset.errPasswordSpaces": "Password must not start or end with spaces",
    "reset.errPasswordAscii": "Password must use ASCII characters only",
    "reset.errPasswordMinLength": "Password must be at least 8 characters",
    "reset.errPasswordComplexity":
      "Password must include uppercase, lowercase, a number, and a special character",
    "reset.errConfirmRequired": "Please confirm your new password",
    "reset.errConfirmMismatch": "Passwords do not match",
    "reset.title": "Set a new password",
    "reset.subtitle": "Enter the 6-digit OTP code and choose a new password",
    "reset.otpLabel": "OTP verification code (6 digits)",
    "reset.notReceived": "Didn't receive the code?",
    "reset.resendCountdown": "Resend code (in {seconds}s)",
    "reset.resendNowBtn": "Resend code now",
    "reset.newPasswordLabel": "New password",
    "reset.newPasswordPlaceholder": "Minimum 8 characters...",
    "reset.hideNewPasswordAria": "Hide new password",
    "reset.showNewPasswordAria": "Show new password",
    "reset.confirmPasswordLabel": "Confirm new password",
    "reset.confirmPasswordPlaceholder": "Re-enter password...",
    "reset.hideConfirmPasswordAria": "Hide confirm password",
    "reset.showConfirmPasswordAria": "Show confirm password",
    "reset.submitBtn": "Save password & sign in",
    "reset.validationError":
      "The OTP code is invalid or expired, or the new password does not meet security requirements.",
    "reset.networkError": "Unable to reach the server. Please try again.",
    "reset.missingEmailError": "Email address is missing. Please request a new OTP code.",
    "reset.resentBanner": "A new OTP verification code has been sent to your inbox.",
    "reset.rateLimitFallback": "Too many requests. Please try again in {seconds} seconds.",
    "reset.heroTitle": "Check your inbox",
    "reset.heroDescWithEmailPrefix": "We sent a 6-digit verification code to",
    "reset.heroDescWithEmailSuffix": ". Please also check your Spam folder.",
    "reset.heroDescNoEmail":
      "Please enter your email on the Forgot Password page to receive a 6-digit code before resetting your password.",
    "reset.heroFooterPrefix": "Verification code is valid for",
    "reset.heroFooterMinutes": "15 minutes",
    "reset.missingEmailTitle": "Missing email information",
    "reset.missingEmailDesc":
      "The password reset link is invalid or missing an email address. Please start again from Forgot Password.",
    "reset.backToForgotBtn": "Back to Forgot Password",
    "reset.loadingFallback": "Loading verification page...",
  },
};
