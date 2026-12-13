# Đặc tả Hợp đồng API, Giao thức WebSocket & Danh mục Màn hình Giao diện (API Contracts, WebSocket Schemas & UI/UX Specs)

- **Mã tài liệu**: `DOC-04-API-UI`
- **Phiên bản**: `2.2` (Bổ sung bộ REST API `/api/v1/admin/*` & 6 màn hình System Admin Portal `SCR-ADM-01..06`)
- **Ngày cập nhật**: 2026-11-29
- **Stack Kỹ thuật**:
  - **Frontend**: `Next.js 15 (App Router, TypeScript, TailwindCSS)`
  - **Backend**: `Python 3.12+ (FastAPI + asyncio/uvloop + Pydantic v2 + SQLAlchemy 2.0 Async)`
- **Tài liệu liên quan**:
  - [01-business-requirements-and-billing.md](../specs/01-business-requirements-and-billing.md)
  - [02-functional-specifications.md](../specs/02-functional-specifications.md)
  - [03-system-architecture-and-techstack.md](../specs/03-system-architecture-and-techstack.md)
  - [epics-and-sub-epics.md](../tasks/epics-and-sub-epics.md)

---

## 1. Cấu trúc Tổ chức Dự án (Monorepo Structure: Next.js trên Amplify + FastAPI Docker trên ECS)

Dự án được tổ chức theo mô hình Monorepo: Frontend (`apps/web`) triển khai trên **AWS Amplify Hosting**, Backend (`apps/backend/Dockerfile`) build/push lên **Amazon ECR** và triển khai lên **Amazon ECS Fargate**. Việc deploy chạy qua **GitHub Actions** (`deploy.yml`) và chỉ kích hoạt khi PR được merge vào `main` kèm label `deploy:dev`/`deploy:prod`:

```text
voicebridgeai/
├── .github/
│   └── workflows/                    # GitHub Actions: CI (backend-ci, frontend-ci, infra-ci, pr-check) + CD label-gated (deploy.yml)
├── apps/
│   ├── web/                          # Next.js 15 (App Router, TypeScript, TailwindCSS; static export for Amplify, standalone for Docker)
│   │   ├── Dockerfile                # Chỉ dùng cho build/kiểm tra local (FE chạy trên Amplify, không deploy lên ECS)
│   │   ├── src/app/                  # Route groups: (auth) [DONE], (dashboard) [Preview], live rooms [Planned]
│   │   ├── src/components/           # auth/*, dashboard/*, layout/* (LanguageSwitcher, SiteFooter), marketing/* (các section của landing `/`) kèm Vitest tests co-located
│   │   ├── src/lib/                  # api-client, api-base, auth-*, room-api, errors/ (VI/EN), i18n/ (types, locale-store, translate, provider, messages/*), seo/ (site-url, faq-json-ld), audio-*, transcript-time
│   │   └── public/worklets/          # pcm-capture-processor.js (AudioWorklet PCM 16kHz 100ms + Energy RMS VAD) [DONE]
│   │
│   └── backend/                      # Python 3.12 (FastAPI + asyncio/uvloop + Pydantic v2)
│       ├── Dockerfile                # Multi-stage python:3.12-slim + uv cho ECS Service "backend"
│       ├── app/
│       │   ├── main.py               # FastAPI App Factory (/api/v1/*, CORS, RFC 7807, Lifespan)
│       │   ├── api/
│       │   │   ├── deps.py           # DI: DB session, Redis, JWKS AccessTokenContext, AuthService
│       │   │   └── v1/               # Routers: health, auth, users, rooms, plans, subscriptions, wallets, webhooks, share_links, admin/* [DONE]
│       │   ├── core/                 # config.py, db.py (asyncpg), security.py, exceptions/ (RFC 7807 package: base, auth, users, rooms, billing)
│       │   ├── models/               # SQLAlchemy 2.0 ORM Models (18 PostgreSQL 16 Tables, incl. wallet_promo_grants, pricing_configs, admin_audit_logs)
│       │   ├── repositories/         # base.py, user_repository.py, plan_repository.py, wallet_repository.py, room_repository.py, share_link_repository.py, admin_*_repository.py
│       │   ├── schemas/              # requests/, responses/, entitlements.py, ws_protocol.py (16-byte >IQBBH frame)
│       │   ├── services/             # auth, user, plan, wallet, payment, receipt, email_templates, entitlement_guard, anti_abuse, notification, token_blocklist
│       │   ├── templates/email/      # Jinja2 email templates (base.html.j2 + _macros + 1 file/event; payment_plan|topup|auto_topup|generic)
│       │   ├── assets/fonts/         # Be Vietnam Pro TTF (SIL OFL) embedded in English PDF receipts for Unicode/Vietnamese customer names
│       │   ├── utils/                # Pure helpers without business logic (billing_display: vi-VN Credit/USD/GMT+7 formatting & English labels)
│       │   ├── integrations/         # cognito, cognito_jwks, s3, ses, stripe, appsync (+ offline mocks)
│       │   ├── ws/                   # v1/{ingest,subscribe}.py (WS routers), handshake.py, audio_ingest.py (WS Binary Audio Ingest, Redis Stream 10s, ACK 500ms, Auto-Pause), ingest_replay.py, subtitle_hub.py, session_clock.py (startTimeMs/endTimeMs + Host clock-skew) [DONE]
│       │   └── workers/              # credit_sweep_worker.py [DONE], auto_topup_worker.py [DONE], transcript_export_worker.py [DONE]
│       ├── alembic/                  # Database Migrations (0001..0020_promo_codes_strict_checks)
│       ├── tests/                    # Pytest-asyncio suite (api/ & unit/ mirroring app/)
│       └── pyproject.toml
│
├── infra/
│   └── terraform/                    # Terraform Multi-Env (environments/{local,dev,prod} + modules/*)
├── docs/                             # specs/, tasks/ (epics & roadmap)
└── Makefile                          # Unified commands: install, lint, format, test, build, tf-validate, deploy-*
```

---

## 2. Đặc tả REST API Endpoints (FastAPI `/api/v1`)

Toàn bộ các endpoint của Host yêu cầu Header `Authorization: Bearer <Cognito_AccessToken>`. Các endpoint của Listener dùng `Authorization: Bearer <Ephemeral_Room_JWT>`.

### Quy chuẩn Error Envelope (RFC 7807 & i18n-Ready Contract)

Mọi phản hồi lỗi REST trả về cấu trúc JSON thống nhất:

```json
{
  "error": {
    "code": "INSUFFICIENT_CREDITS_TO_OPEN_ROOM",
    "message": "Insufficient credits to open room",
    "details": {
      "requiredCredits": "138.00",
      "availableCredits": "50.00"
    }
  }
}
```

- `error.code`: Mã lỗi domain `UPPER_SNAKE_CASE` duy nhất cho từng điều kiện lỗi (ví dụ `EMAIL_ALREADY_REGISTERED`, `AVATAR_FILE_TYPE_INVALID`), đóng vai trò key i18n cho Frontend.
- `error.message`: Chuỗi chẩn đoán tiếng Anh ngắn gọn phục vụ developer/Swagger/CloudWatch logs (Frontend **không** render trực tiếp lên UI).
- `error.details`: Chỉ chứa tham số an toàn cho UI interpolation (`retryAfter`, `requiredPlan`, `currentPlan`, `feature`, `requiredCredits`, `availableCredits`, `maxListeners`, hoặc metadata `loc` đã sanitize cho `422 VALIDATION_ERROR`). Chi tiết nội bộ của AWS/Stripe hoặc input nhạy cảm chỉ được log ở Backend.

### 2.1. Phân hệ Hệ thống, Xác thực & Hồ sơ (`Health, Auth & Profile`)

| Method | Endpoint | Quyền | Trạng thái | Mô tả & Payload chính |
| :---: | :--- | :---: | :---: | :--- |
| `GET` | `/api/v1/health` | Public | `DONE` | Health & Dependency Probe (`200`: `{"status": "ok", "service": ..., "env": ..., "checks": {"database": "ok", "redis": "ok"}, "latenciesMs": {"database": ..., "redis": ...}}`; trả `503` `status: "degraded"` khi DB hoặc Redis lỗi, hoặc `status: "draining"` khi ECS Task đang `SIGTERM` draining). |
| `POST` | `/api/v1/auth/register` | Public | `DONE` | Đăng ký Host (`email`, `password`, `fullName`, tuỳ chọn `role` = `HOST` \| `LISTENER`, mặc định `HOST`, giá trị khác bị `422`; tài khoản luôn được tạo với vai trò `HOST`; `confirmPassword` chỉ kiểm tra ở frontend, không gửi lên API) qua Cognito `SignUp` + `AntiAbuseService` -> `201 Created` (`CONFIRMATION_REQUIRED`) hoặc `409 Conflict` khi email đã tồn tại. |
| `POST` | `/api/v1/auth/confirm` | Public | `DONE` | Xác thực OTP 6 số (`email`, `otpCode`) -> `200 OK` (`{"status": "CONFIRMED"}`). Transaction ACID khởi tạo `users`, `user_profiles`, `wallets` (Welcome Bonus `200 Cr`) và `payment_transactions`. |
| `POST` | `/api/v1/auth/resend-otp` | Public | `DONE` | Gửi lại OTP kích hoạt (`email`) với Redis cooldown 60s (`retryAfter: 60`). |
| `POST` | `/api/v1/auth/login` | Public | `DONE` | Đăng nhập (`email`, `password`, `rememberMe`). Trả `tokens` (`accessToken`, `idToken`, `expiresIn`, `tokenType`) + `user` trong JSON; `refreshToken` chỉ được set qua HttpOnly cookie `ws_refresh_token` (`Path=/api/v1/auth`, `SameSite=Lax`, `Cache-Control: no-store`). |
| `POST` | `/api/v1/auth/admin/login` | Public (Enforces `ADMIN`) | `DONE` | Đăng nhập riêng cho System Admin: xác thực Cognito xong kiểm tra bắt buộc `user.role == "ADMIN"` & `status == "ACTIVE"` (nếu không -> thu hồi token Cognito vừa cấp, không set cookie, trả `403 ADMIN_ACCESS_REQUIRED`). |
| `POST` | `/api/v1/auth/refresh` | Cookie | `DONE` | Làm mới `accessToken` & `idToken` ngầm **chỉ nhận cookie** `ws_refresh_token` (không chấp nhận body token để bảo vệ HttpOnly). Tự động xóa cookie nếu token hết hạn/bị thu hồi. |
| `POST` | `/api/v1/auth/logout` | Host | `DONE` | Đăng xuất (`204 No Content`), hỗ trợ `{"globalSignOut": true/false}` -> Cognito `RevokeToken`/`GlobalSignOut` + ghi Redis Token Blocklist + xóa auth cookies. |
| `POST` | `/api/v1/auth/forgot-password` | Public | `DONE` | Gửi OTP đặt lại mật khẩu (`email`) với Redis rate limit 3 lần/15 phút, phản hồi đồng nhất chống enumeration. |
| `POST` | `/api/v1/auth/reset-password` | Public | `DONE` | Xác nhận OTP + mật khẩu mới (`email`, `otpCode`, `newPassword`), giới hạn 5 lần sai OTP, tự động `GlobalSignOut` thu hồi toàn bộ phiên cũ và xóa cookies. |
| `GET` | `/api/v1/users/me` | Host | `DONE` | Lấy thông tin hồ sơ Host, preferences, VAT, gói `subscription`, `entitlements` & số dư ví 3 ngăn Credit. |
| `PATCH` | `/api/v1/users/me/profile` | Host | `DONE` | Cập nhật `fullName`, `phoneNumber` (E.164), `timezone`, `bio`. |
| `PATCH` | `/api/v1/users/me/preferences` | Host | `DONE` | Cập nhật `defaultSourceLang`, `defaultTargetLangs`, `preferences` JSON. |
| `PUT` | `/api/v1/users/me/billing-info` | Host | `DONE` | Cập nhật `companyName`, `taxCode` (10/13 số), `companyAddress` xuất hóa đơn VAT. |
| `POST` | `/api/v1/users/me/avatar/upload-url` | Host | `DONE` | Sinh S3 Presigned POST policy tải ảnh đại diện (ràng buộc `Content-Type` JPEG/PNG/WebP và `content-length-range` 1B..2MB). |
| `POST` | `/api/v1/users/me/avatar/confirm` | Host | `DONE` | Xác nhận object S3 (`head_object` kiểm tra tồn tại, kích thước `<= 2MB`, MIME hợp lệ, phần mở rộng `s3_key` khớp `Content-Type` — lệch trả `400 AVATAR_FILE_TYPE_INVALID`, chống IDOR) và lưu CloudFront CDN URL. |
| `POST` | `/api/v1/users/me/change-password` | Host | `DONE` | Đổi mật khẩu qua Amazon Cognito `ChangePassword`, thu hồi toàn bộ phiên cũ (`GlobalSignOut` + Redis token blocklist) và xóa refresh cookie. |
| `DELETE` | `/api/v1/users/me` | Host | `DONE` | **Xóa tài khoản & dữ liệu cá nhân (`FR-107`, GDPR/PDPA)**: Yêu cầu `{"confirmation": "DELETE", "password": "<current_password>"}` (xác thực lại mật khẩu qua Cognito trước khi xóa để chống CSRF/XSS token theft), chặn `409` nếu còn phòng `ACTIVE`/`PAUSED`, huỷ ngay Stripe subscription đang chạy **trước** khi xóa Cognito (Stripe lỗi -> `503 ACCOUNT_DELETION_SUBSCRIPTION_CANCEL_FAILED`, tài khoản giữ nguyên; subscription đã không còn trên Stripe thì coi như đã huỷ) và chuyển `subscriptions.status = CANCELLED` (giữ `external_subscription_id` để đối chiếu webhook đến muộn), đóng mọi phòng `IDLE` & ẩn danh metadata phòng, ẩn danh `room_transcripts`, xóa Cognito user, thu hồi toàn bộ phiên Redis, ẩn danh PII (giữ sổ cái kế toán), xóa avatar + transcript/TTS S3 và live transcript/buffer Redis của các phòng thuộc Host, lưu `deleted_account_records` (cooldown 7 ngày mới đăng ký lại được & không cấp quyền lợi tài khoản mới; phản hồi chung chống email enumeration). |

### 2.2. Phân hệ Quản lý Phòng & Tham gia (`Rooms & Sessions`)

| Method | Endpoint | Quyền | Trạng thái | Mô tả & Payload chính |
| :---: | :--- | :---: | :---: | :--- |
| `POST` | `/api/v1/rooms` | Host | `DONE` | **Tạo phòng mới** (`FR-201`). Kiểm tra `EntitlementGuard` & ví đủ $\ge 10$ phút (`402`).<br>- **Body**: `{"title": "Hội thảo AI", "mode": "BROADCAST", "sourceLang": "vi-VN", "targetLangs": ["en-US", "ja-JP", "ko-KR"], "allowListenerDownload": true, "passcode": null}`<br>- **Response (`201`)**: `{"roomId": "rm_...", "roomCode": "849-201", "status": "IDLE", "joinUrl": "https://.../r/849-201", "estimatedBurnRatePerMinCredits": "9.70", "duplexRouting": {...}}` |
| `GET` | `/api/v1/rooms` | Host | `DONE` | Danh sách các phòng đã tạo của Host (phân trang `limit`/`offset`, lọc theo `status`). |
| `GET` | `/api/v1/rooms/check/{roomCode}` | Public (Guest) | `DONE` | Kiểm tra mã phòng trước khi tham gia (`404` không tồn tại, `410` phòng đã kết thúc). |
| `POST` | `/api/v1/rooms/join` | Public (Guest) | `DONE` | **Người nghe vào phòng** (`FR-106`, `FR-202`). Verify passcode (rate-limit 5 lần/5p), kiểm tra `maxListeners` nguyên tử (`429` khi đầy), cấp Ephemeral JWT 4h chỉ `SUBSCRIBE`.<br>- **Body**: `{"roomCode": "849-201", "passcode": null, "displayName": "Minh", "preferredLang": "ja-JP"}`<br>- **Response (`200`)**: `{"roomId": "rm_...", "listenerId": "lst_...", "ephemeralToken": "eyJ...", "appSyncEndpoint": "https://...", "channelPrefix": "/rooms/rm_.../<secret>", "realtime": {"transport": "appsync", "realtimeUrl": "wss://.../event/realtime", "apiKey": "...", "channelPrefix": "/rooms/rm_.../<secret>"} \| null}` |
| `GET` | `/api/v1/rooms/{roomId}` | Host / Listener | `DONE` | Lấy chi tiết cấu hình phòng, trạng thái hiện tại, sĩ số online và trạng thái biên bản (`transcriptStatus`: `NONE` \| `PENDING` \| `READY` \| `FAILED` \| `DELETED`; `summaryStatus`: `NONE` \| `PROCESSING` \| `READY` \| `FAILED` \| `DELETED`). |
| `GET` | `/api/v1/rooms/{roomId}/qr` | Host | `DONE` | Sinh mã QR chia sẻ phòng (`?format=svg\|png` qua `segno`). |
| `POST` | `/api/v1/rooms/{roomId}/heartbeat` | Listener | `DONE` | Duy trì hiện diện (TTL `90s` trên Redis ZSET để chịu được browser throttle ở tab nền), đồng bộ `tts_count` nguyên tử theo `entitlements.allowTts`. |
| `PATCH` | `/api/v1/rooms/{roomId}/languages` | Host | `DONE` | Cập nhật danh sách `targetLangs` (`<= maxTargetLangs`) **chỉ khi phòng `IDLE`** (`409 Conflict` sau `START`), đồng bộ Redis & bắn `CONFIG_UPDATED` (`FR-203`). |
| `PATCH` | `/api/v1/rooms/{roomId}/permissions` | Host | `DONE` | Cập nhật quyền `allowListenerDownload` (`BUSINESS+`) **chỉ khi phòng `IDLE`** (`409 Conflict` sau `START`) & bắn `CONFIG_UPDATED`. |
| `POST` | `/api/v1/rooms/{roomId}/state` | Host | `DONE` | Điều khiển trạng thái phòng (`FR-205`): `{"action": "START" \| "PAUSE" \| "RESUME" \| "END_ROOM"}` (giới hạn 15p gói `FREE`, kiểm tra ví $\ge 5$ phút khi `RESUME`). |
| `POST` | `/api/v1/rooms/{roomId}/speakers` | Host | `TODO` | Cấp / thu hồi quyền Diễn giả phụ (`Co-Host / Multi-Speaker`, `FR-207`, `BUSINESS`: tối đa 3, `ENTERPRISE`: tối đa 10). |
| — | *(không có endpoint riêng)* | Listener | `DONE` | Bật/tắt nhận giọng đọc TTS (`FR-404`) đã được gộp vào `POST /api/v1/rooms/{roomId}/heartbeat` ở trên (field `ttsEnabled`) thay vì một endpoint `tts-toggle` riêng — cùng một lời gọi vừa giữ hiện diện vừa đồng bộ `tts_count` nguyên tử. |

### 2.3. Phân hệ Lịch sử Bản dịch, Tải xuống & Tóm tắt AI (`Transcripts & AI Summary`)

| Method | Endpoint | Quyền | Trạng thái | Mô tả & Payload chính |
| :---: | :--- | :---: | :---: | :--- |
| `GET` | `/api/v1/rooms/{roomId}/transcripts` | Host / Listener | `DONE` *(Redis + S3 `master.json`)* | **Đồng bộ lịch sử phụ đề** khi vào phòng muộn hoặc F5 trang (`FR-402`).<br>- **Query**: `?lang=ja-JP&afterSeq=0&limit=200`<br>- **Response (`200`)**: Danh sách các câu `Final` lấy từ Redis `transcript_log` (khi phòng đang ACTIVE hoặc export chưa `READY`) hoặc từ `master.json` trên S3 (khi export `READY`; trả `[]` nếu `DELETED`); mỗi câu kèm `startTimeMs`/`endTimeMs` tính từ lúc phiên bắt đầu (mục 3.2) và `backfill` (`true` cho câu bổ sung sau khi Diễn giả nối lại, `03` mục 2.6.5; mặc định `false`). |
| `GET` | `/api/v1/rooms/{roomId}/transcripts/export` | Host / Listener* | `DONE` | **Tải file biên bản dịch** (`FR-406`). *(Listener chỉ tải được nếu `allowListenerDownload == true`)*.<br>- **Query**: `?format=txt\|md\|srt\|vtt\|csv&lang=ja-JP` (`lang` chỉ áp dụng cho `srt`/`vtt`; bỏ trống chọn target lang đầu tiên hoặc source lang).<br>- **Response (`200`)**: `{"downloadUrl": "https://s3.../presigned-url...", "expiresInSec": 3600}` (`Content-Disposition: attachment` với tên file ASCII `<roomCode\|roomId>[-<lang>].<ext>`).<br>- **Lỗi**: `400 TRANSCRIPT_LANGUAGE_NOT_AVAILABLE`, `403 UPGRADE_REQUIRED` / `TRANSCRIPT_DOWNLOAD_NOT_ALLOWED`, `404 TRANSCRIPT_NOT_FOUND`, `409 TRANSCRIPT_NOT_READY`, `410 TRANSCRIPT_DELETED`. |
| `POST` | `/api/v1/rooms/{roomId}/summary` | **Chỉ Host** | `DONE` | **Kích hoạt AI Tóm tắt Nội dung** qua Amazon Bedrock (`FR-407`, đồng bộ).<br>- Nếu đã có (`summaryStatus == READY`): Trả về ngay bản tóm tắt (`cached: true`), không trừ tiền (`0 Cr`).<br>- Nếu chưa có: Đọc `master.json`, gọi Bedrock Converse + dịch song song (nếu `BUSINESS+`), lưu `transcripts/{roomId}/summary/{generationId}.json`, trừ phí 1 lần vào ví Host (`cached: false`).<br>- **Response (`200`)**: Xem **Mục 3.4** (kèm `cached`). **Lỗi**: `402 INSUFFICIENT_WALLET_BALANCE`, `403 UPGRADE_REQUIRED`, `404 TRANSCRIPT_NOT_FOUND`, `409 SUMMARY_IN_PROGRESS` / `SUMMARY_TRANSCRIPT_EMPTY` / `TRANSCRIPT_NOT_READY`, `410 TRANSCRIPT_DELETED`, `502 SUMMARY_GENERATION_FAILED`. |
| `GET` | `/api/v1/rooms/{roomId}/summary` | Host / Listener* | `DONE` | **Xem bản Tóm tắt AI đã tạo** (`?lang=vi-VN`, `cached: true`). *(Listener chỉ đọc được khi `allowListenerDownload == true`, ngược lại trả `403 TRANSCRIPT_DOWNLOAD_NOT_ALLOWED`).* **Lỗi**: `400 SUMMARY_LANGUAGE_NOT_AVAILABLE`, `404 SUMMARY_NOT_FOUND`. |
| `DELETE` | `/api/v1/rooms/{roomId}/transcripts` | **Chỉ Host** | `DONE` | **Xóa biên bản dịch & AI Summary trên S3** (`FR-107`, GDPR/PDPA) theo yêu cầu quyền riêng tư của Host; trả `204 No Content` (idempotent; `502 BAD_GATEWAY` nếu xoá S3 lỗi, biên bản giữ nguyên trạng thái để thử lại), đặt `exportStatus = DELETED` và thu hồi toàn bộ link chia sẻ (`FR-409`). |
| `POST` | `/api/v1/rooms/{roomId}/share-links` | **Chỉ Host** | `DONE` | **Tạo link chia sẻ xem lại biên bản** (`FR-409`). Chỉ khi phòng `ENDED` (`409 ROOM_NOT_ENDED`).<br>- **Body**: `{"expiresInDays": 7, "includeSummary": true, "allowDownload": false}` (`expiresInDays` ∈ `1 \| 7 \| 30 \| null`; `null` = tới khi biên bản hết hạn; luôn bị giới hạn bởi `room_transcripts.expires_at`).<br>- **Response (`201`)**: `{"id": "...", "url": "https://<domain>/s/<token>", "tokenHint": "a1B2", "includeSummary": true, "allowDownload": false, "expiresAt": "...", "createdAt": "..."}` — `url` chỉ trả **một lần**.<br>- **Lỗi**: `403 UPGRADE_REQUIRED` (`allowDownload` khi gói < `BUSINESS`), `409 SHARE_LINK_LIMIT_REACHED` (đã có `10` link còn hiệu lực). |
| `GET` | `/api/v1/rooms/{roomId}/share-links` | **Chỉ Host** | `DONE` | **Danh sách link chia sẻ** của phòng (không bao giờ trả token): `{"items": [{"id", "tokenHint", "includeSummary", "allowDownload", "expiresAt", "revokedAt", "accessCount", "lastAccessedAt", "createdAt"}]}`. |
| `DELETE` | `/api/v1/rooms/{roomId}/share-links/{linkId}` | **Chỉ Host** | `DONE` | **Thu hồi link chia sẻ** (đặt `revoked_at`, `204`). Có hiệu lực ngay ở request kế tiếp. |

**Endpoint công khai qua link chia sẻ** (`FR-409`, không cần đăng nhập; token nằm trong path, không ghi vào log ứng dụng; giới hạn `60 request/phút/IP` với mã lỗi `429 SHARE_LINK_RATE_LIMITED`). Token sai, đã thu hồi hoặc hết hạn đều trả `404 SHARE_LINK_NOT_FOUND`; mỗi lần mở trang (`GET /api/v1/shared/{token}`) cập nhật `accessCount` / `lastAccessedAt` (best-effort).

| Method | Endpoint | Trạng thái | Mô tả & Payload chính |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/shared/{token}` | `DONE` | Metadata để dựng trang `SCR-07`: `{"roomTitle", "sourceLang", "targetLangs", "startedAt", "endedAt", "totalDurationSec", "exportStatus", "summaryAvailable", "includeSummary", "allowDownload", "exportFormats", "linkExpiresAt"}` (`exportFormats` = định dạng được tải theo gói Host, rỗng nếu `allowDownload = false`). |
| `GET` | `/api/v1/shared/{token}/transcripts` | `DONE` | Biên bản theo ngôn ngữ, cùng query và response với `GET /rooms/{roomId}/transcripts` (`?lang=&afterSeq=&limit=`). |
| `GET` | `/api/v1/shared/{token}/summary` | `DONE` | Tóm tắt AI (`?lang=`), cùng cấu trúc mục 3.4. `404` nếu link không bật `includeSummary` hoặc Host chưa tạo tóm tắt. Không bao giờ kích hoạt Bedrock, không phát sinh Credit. |
| `GET` | `/api/v1/shared/{token}/export` | `DONE` | Tải file (`?format=&lang=`), trả S3 Pre-signed URL như `GET /rooms/{roomId}/transcripts/export`. `403` nếu link không bật `allowDownload` hoặc định dạng nằm ngoài `exportFormats` của gói Host. |

### 2.4. Phân hệ Gói Dịch vụ, Ví Credit 3 Ngăn, Nạp tiền & Lịch sử (`Plans, Subscriptions, Wallets & Billing`)

| Method | Endpoint | Quyền | Mô tả & Payload chính |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/plans` | Public | Danh sách 4 gói Subscription cố định (`FREE`/`PRO`/`BUSINESS`/`ENTERPRISE`), `monthlyCredits`, `topupBonusPct` và `entitlements`. |
| `GET` | `/api/v1/credit-packs` | Host | Danh sách 3 gói Top-up lẻ cố định (`PACK_S`/`PACK_M`/`PACK_L`) kèm số Credit bonus tính sẵn theo gói của Host. |
| `GET` | `/api/v1/subscriptions/me` | Host | Thông tin gói hiện tại, ngày hết chu kỳ, `cancelAtPeriodEnd` và object `entitlements`. |
| `POST` | `/api/v1/subscriptions/checkout` | Host | Mua mới / Nâng cấp gói cố định (`{"planCode": "PRO", "provider": "STRIPE" | "VIETQR", "promoCode"?: "SAVE20"}`). `promoCode` chỉ áp dụng cho `STRIPE` (`422 PROMO_CODE_NOT_APPLICABLE` nếu dùng `VIETQR`); nếu chính Host còn phiên Stripe `open` giữ mã này (bấm Back rồi mua lại, hoặc đổi gói), backend expire phiên cũ (`POST /v1/checkout/sessions/{id}/expire`), chuyển giao dịch cũ sang `CANCELLED` (`expiredReason = superseded_by_new_checkout`) rồi mở phiên mới; phiên cũ đã thanh toán nhưng chưa nhận webhook thì trả `409 PROMO_CODE_CHECKOUT_PENDING`. Với `VIETQR`: trả `txCode` (`TR\d{6}`), `qrCodeDataUrl` (PNG Base64), `qrPayload` EMVCo, `amountVnd`, `exchangeRate`, `bankBin`/`bankName`/`accountNumber`/`accountName`, `expiresAt` (TTL 15 phút). |
| `POST` | `/api/v1/subscriptions/cancel` | Host | Hủy gia hạn cuối chu kỳ (`cancel_at_period_end = true`). |
| `POST` | `/api/v1/subscriptions/downgrade` | Host | Lên lịch hạ xuống gói trả phí thấp hơn từ kỳ gia hạn kế tiếp (`{"planCode": "PRO"}`): đổi Price Stripe với `proration_behavior=none`, lưu `scheduledPlanCode`, bỏ `cancel_at_period_end`; trả `SubscriptionDetail`. `400 PLAN_DOWNGRADE_NOT_AVAILABLE` nếu không phải subscription Stripe `ACTIVE`, gói đích là `FREE` hoặc không thấp hơn gói hiện tại; `503 PLAN_STRIPE_PRICE_NOT_CONFIGURED` nếu gói chưa có `stripe_price_id`. Checkout gói thấp hơn khi đang `ACTIVE` trả `400 PLAN_DOWNGRADE_REQUIRES_SCHEDULE`. |
| `DELETE` | `/api/v1/subscriptions/downgrade` | Host | Hủy lịch hạ gói, giữ gói hiện tại: đổi Price Stripe về gói hiện tại (`proration_behavior=none`) và xoá `scheduledPlanCode`; trả `SubscriptionDetail`. `400 PLAN_DOWNGRADE_NOT_AVAILABLE` nếu không có lịch hạ xuống gói trả phí (lịch hủy về `FREE` dùng checkout để gia hạn lại); `503 PLAN_STRIPE_PRICE_NOT_CONFIGURED` nếu gói hiện tại chưa có `stripe_price_id`. |
| `GET` | `/api/v1/wallets/me` | Host | Lấy số dư chi tiết 3 ngăn (`promoCredits`, `planCredits`, `topupCredits`, `totalCredits`, mốc hết hạn) & cài đặt Auto Top-up/Degrade. |
| `POST` | `/api/v1/wallets/topup` | Host | **Mua gói Top-up Credit cố định** (`FR-501`): `{"packCode": "PACK_M", "provider": "STRIPE" | "VIETQR", "promoCode"?: "SAVE20"}` (quy tắc `promoCode` và expire phiên cũ như `/subscriptions/checkout`) -> trả `transactionId`, `checkoutUrl` (Stripe) hoặc `txCode` + `qrCodeDataUrl` + thông tin chuyển khoản VND (VietQR). |
| `POST` | `/api/v1/wallets/promo-preview` | Host | Kiểm tra mã `STRIPE_DISCOUNT` (`{"code", "itemType": "SUBSCRIPTION" | "TOPUP"}`) và tính giá cho **mọi** gói trả phí (trừ `FREE`) hoặc mọi Credit Pack để UI hiện giá sau giảm trên từng thẻ: trả `code`, `itemType`, `discountType`, `discountValue`, `duration`, `durationInMonths`, `items: [{itemCode, originalAmountUsd, discountAmountUsd, finalAmountUsd, eligible, reasonCode}]`. Lỗi theo mã trả 4xx (`INVALID_OR_EXPIRED_PROMO_CODE`, `PROMO_CODE_TYPE_MISMATCH`, `422 PROMO_CODE_NOT_APPLICABLE`, `PROMO_CODE_REDEMPTION_LIMIT_REACHED`, `PROMO_CODE_ALREADY_REDEEMED`); lỗi theo món trả trong item với `eligible = false` và `reasonCode` ∈ `PROMO_CODE_MIN_AMOUNT_NOT_MET`, `PROMO_CODE_BELOW_STRIPE_MINIMUM` (top-up sau giảm trong khoảng `$0.01`–`$0.49`, dưới mức thu tối thiểu `$0.50` của Stripe). Phiên checkout `open` của chính Host không chặn preview và không tính vào giới hạn lượt (sẽ bị expire khi Host checkout lại). Checkout chỉ gửi `promoCode` cho món `eligible`. Giới hạn `20` lần/phút/Host (cửa sổ cố định trên Redis, Redis lỗi thì cho qua), **dùng chung** với `POST /subscriptions/checkout` và `POST /wallets/topup` (Stripe) khi có `promoCode` để không thể dò mã qua checkout; checkout không kèm mã không bị giới hạn. Vượt trả `429 PROMO_PREVIEW_RATE_LIMITED` kèm `details.retryAfter` (giây). |
| `GET` | `/api/v1/wallets/transactions/{transactionId}` | Host | Kiểm tra trạng thái giao dịch thanh toán của Host (`PENDING` / `SUCCEEDED` / `EXPIRED` / `FAILED`, tự chuyển `EXPIRED` nếu quá TTL 15 phút) phục vụ polling 3s trên modal VietQR. |
| `POST` | `/api/v1/wallets/transactions/{transactionId}/cancel-checkout` | Host | Trả lại chỗ giữ của checkout Stripe khi Host bấm hủy trên Stripe Checkout. Backend luôn gắn `tx=<transactionId>` vào cancel URL (mặc định `/dashboard/billing?checkout=cancel&type=...` hoặc `cancelUrl` client gửi); trang billing thấy `checkout=cancel` hoặc `topup=cancel` kèm `tx` thì gọi endpoint này ngầm (lỗi bỏ qua). Backend expire phiên Stripe rồi chuyển giao dịch `PENDING` sang `CANCELLED` (`expiredReason = cancelled_by_host`), nên lượt dùng mã giảm giá được trả lại ngay thay vì chờ TTL 37 phút. Idempotent: giao dịch đã kết thúc, VietQR, hoặc chưa có `stripeSessionId` thì giữ nguyên; phiên đã thanh toán thì giữ `PENDING` chờ webhook. Trả `{transactionId, status}`; giao dịch không tồn tại hoặc của Host khác trả `404 PAYMENT_TRANSACTION_NOT_FOUND`. |
| `POST` | `/api/v1/webhooks/payment/{provider}` | Webhook | Nhận kết quả thanh toán từ Stripe / VietQR (`FR-502`). Verify HMAC/Apikey + Idempotency -> kích hoạt Subscription hoặc cộng `topup_credits` + đồng bộ Redis `wallet:{hostId}:credits`. Stripe events: `checkout.session.completed` / `checkout.session.async_payment_succeeded`, `checkout.session.expired` (chuyển giao dịch `PENDING` -> `CANCELLED`), `invoice.paid` (chỉ xử lý `billing_reason == "subscription_cycle"`, bỏ qua hoá đơn đến muộn có `invoice_period[0] <= current_period_start`), `invoice.payment_failed`, `customer.subscription.deleted`, và `payment_intent.succeeded` / `payment_intent.payment_failed` (chỉ chốt giao dịch `AUTO_TOP_UP` đang `PENDING`, `FR-503`). **VietQR (`POST /api/v1/webhooks/payment/vietqr`)**: xác thực `Authorization: Apikey` hoặc `X-Sepay-Signature` (HMAC-SHA256), khớp `TR\d{6}` (không khớp khi liền sau còn chữ số), chỉ đổi trạng thái giao dịch `PENDING`/`EXPIRED` (khoá `FOR UPDATE`), nhận khi thiếu `< 1.000 VND` hoặc chuyển dư (ghi `overpaidVnd`), TTL 15 phút + ân hạn 30 phút cho khoản chuyển trễ, hủy subscription Stripe cũ nếu Host chuyển sang VietQR (lỗi -> `pendingStripeCancel`, sweep thử lại) và gửi email `PAYMENT_SUCCEEDED`. Response `{"received": true, "status": ..., "txCode": ...}` với `status` ∈ `processed`, `already_processed`, `duplicate_manual_review`, `amount_mismatch`, `expired_manual_review`, `host_deleted_refund_required`, `unmatched`, `ignored` (luôn `200` để SePay không gửi lại; chi tiết `FR-502`). |
| `PUT` | `/api/v1/wallets/auto-topup` | Host | Cấu hình tự động nạp gói Credit (`FR-503`, `BUSINESS+`): `{"enabled": true, "thresholdCredits": 500, "packCode": "PACK_M", "paymentMethodId": "pm_..."}`. |
| `GET` | `/api/v1/wallets/me/topup-history` | Host | **Lịch sử Nạp tiền & Mua gói** (`FR-508`, phân trang + lọc theo loại/cổng/ngày + tải biên lai PDF VAT). |
| `GET` | `/api/v1/wallets/me/usage-history` | Host | **Lịch sử Sử dụng Credit** từ `credit_ledger` (`FR-508`, theo phiên phòng, AI Summary, Credit hết hạn + phân bổ 3 ngăn). |
| `GET` | `/api/v1/wallets/me/sessions/{roomId}/breakdown` | Host | Chi tiết đối soát từng giây thực tế (`audioSeconds`, `listenerSeconds`, `mtChars`, `ttsChars`, `creditsDeducted`, biểu đồ + xuất CSV). |
| `GET` | `/api/v1/rooms/{roomId}/analytics?format=json\|csv\|pdf` | Host | Thống kê phiên (`peakListeners`, `avgListeners`, `timeline`, `languageDistribution`, `creditBreakdown`). Mọi gói xem KPIs + Credit Breakdown (`BASIC`); `BUSINESS+` (`DETAILED_CSV`) xem biểu đồ & xuất CSV; `ENTERPRISE` (`DETAILED_PDF`) xuất PDF (`FR-408`). |

### 2.5. Phân hệ Quản trị Hệ thống (`System Admin Portal — /api/v1/admin/*`, yêu cầu `role == ADMIN`)

Tất cả các endpoint ghi/sửa/xóa dưới đây bắt buộc gửi trường `reason` và tự động lưu vết bất biến vào `admin_audit_logs`:

| Method | Endpoint | Chức năng | Mô tả & Payload chính |
| :---: | :--- | :---: | :--- |
| `GET` | `/api/v1/admin/stats/overview` | `FR-604` | `DONE` — Tổng quan Doanh thu (Stripe/VietQR/Refund), Credit cấp/dùng/hết hạn, AWS/Azure/Bedrock COGS, Gross Margin % (`< 55%` cảnh báo `isLowMarginAlert`), phòng live, người nghe online & DAU/MAU (`?period=day\|week\|month\|custom&startDate=&endDate=`). |
| `GET` | `/api/v1/admin/hosts` | `FR-605` | `DONE` — Danh sách Host (tìm email/tên/ID, lọc theo `planCode`, `status`). |
| `GET` | `/api/v1/admin/hosts/{hostId}` | `FR-605` | `DONE` — Hồ sơ 360° của 1 Host (Profile + VAT, Subscription, Ví 3 ngăn, Lịch sử Nạp/Sử dụng, Danh sách phòng). |
| `POST` | `/api/v1/admin/hosts/{hostId}/status` | `FR-605` | `DONE` — Khóa / Mở khóa tài khoản (`{"status": "SUSPENDED" | "ACTIVE", "reason": "..."}`). Khi `SUSPENDED` -> `GlobalSignOut` + đóng an toàn phòng đang chạy. |
| `POST` | `/api/v1/admin/hosts/{hostId}/subscription` | `FR-605` | `DONE` — Gán / Gia hạn gói thủ công cho khách Enterprise B2B (`planCode`, `durationDays`, `reason`). |
| `POST` | `/api/v1/admin/wallets/{hostId}/adjust` | `FR-605` | `DONE` — Cộng / Trừ Credit thủ công theo ngăn (`bucket: PROMO|PLAN|TOPUP`, `creditsDelta`, `expiresDays`, `reason`). |
| `GET`/`PUT` | `/api/v1/admin/anti-abuse/domains` | `FR-605` | `DONE` — Quản lý danh sách chặn `disposable_email_domains`. |
| `GET`/`DELETE` | `/api/v1/admin/anti-abuse/rate-limits`, `/api/v1/admin/anti-abuse/rate-limits/{targetIp}` | `FR-605` | `DONE` — Xem & gỡ IP bị rate-limit đăng ký gói `FREE` (ghi Audit Log). |
| `GET`/`DELETE` | `/api/v1/admin/anti-abuse/deleted-cooldowns`, `/api/v1/admin/anti-abuse/deleted-cooldowns/{recordId}` | `FR-605` | `DONE` — Tra cứu & gỡ sớm cooldown 7 ngày (`deleted_account_records`) cho tài khoản xóa nhầm (ghi Audit Log). |
| `POST` | `/api/v1/admin/rooms/{roomId}/retry-export` | `FR-605` | `DONE` — Kích hoạt lại xuất S3 biên bản khi `export_status = FAILED` từ Hồ sơ 360° Host. |
| `DELETE` | `/api/v1/admin/share-links/{linkId}` | `FR-605` | `DONE` — Thu hồi khẩn cấp link chia sẻ biên bản (`FR-409`) bị rò rỉ/vi phạm (ghi Audit Log). |
| `GET`/`PUT` | `/api/v1/admin/plans`, `/api/v1/admin/plans/{code}` | `FR-606` | `DONE` — Danh sách & chỉnh sửa giá cố định, `monthlyCredits`, `topupBonusPct`, `isActive` và JSON `entitlements` (tự invalidate Redis cache `host:*:entitlements`). |
| `GET`/`PUT` | `/api/v1/admin/credit-packs`, `/api/v1/admin/credit-packs/{code}` | `FR-606` | `DONE` — Danh sách & chỉnh sửa giá cố định, `baseCredits`, `isActive` của `PACK_S`/`M`/`L`. |
| `GET`/`PUT` | `/api/v1/admin/pricing` | `FR-606` | `DONE` — Quản lý bảng đơn giá Credit động (`STT`/`MT`/`TTS`/`Listeners`/`AI Summary`) và tỷ giá `USD -> VND` (có versioning + sync Redis `pricing:active`). |
| `GET` | `/api/v1/admin/transactions` | `FR-607` | `DONE` — Tra cứu `payment_transactions` toàn sàn (lọc theo cổng, trạng thái, `tx_id`/`txCode`/email, ngày). Mỗi item có `reviewFlags: string[]` gồm các mục còn mở: `LATE_TRANSFER`, `AMOUNT_MISMATCH` (chỉ khi còn `PENDING`/`EXPIRED`), `OVERPAID`, `HOST_DELETED` (đến khi hoàn tiền), `DUPLICATE_TRANSFER`, `STRIPE_CANCEL_PENDING`, `PROMO_REUSED` (Host đã dùng mã `STRIPE_DISCOUNT` này ở giao dịch trước, ví dụ thanh toán async quá cửa sổ giữ chỗ; mở đến khi hoàn tiền). |
| `GET` | `/api/v1/admin/transactions/export` | `FR-607` | `DONE` — Xuất CSV đối soát kế toán `payment_transactions` (UTF-8 BOM, chống CSV injection) kèm thông tin hóa đơn VAT (`user_profiles`). |
| `POST` | `/api/v1/admin/transactions/{txId}/reconcile` | `FR-607` | `DONE` — **Khớp lệnh VietQR thủ công** (`bankRefCode`, `reason`) khi khách chuyển khoản sai nội dung (idempotent `FOR UPDATE`). |
| `POST` | `/api/v1/admin/transactions/{txId}/refund` | `FR-607` | `DONE` — Hoàn tiền Stripe (gọi Stripe Refund API) hoặc đánh dấu hoàn tiền VietQR + trừ ngược Credit tương ứng (`reason`). |
| `GET`/`POST`/`PATCH` | `/api/v1/admin/promos`, `/api/v1/admin/promos/{promoId}` | `FR-608` | `DONE` — Tạo, sửa, bật/tắt tức thì mã Promo & thống kê lượt đổi / Credit đã dùng vs còn lại vs hết hạn (`utilizationRatePct`). Body tạo mã có `promoType` = `CREDIT_GRANT` (`creditAmount`) hoặc `STRIPE_DISCOUNT` (`discountType` = `PERCENT` \| `AMOUNT_USD`, `discountValue`, `appliesTo` = `SUBSCRIPTION` \| `TOPUP` \| `BOTH`, `minAmountUsd`?, `duration` = `once` \| `repeating`, `durationInMonths` 1-12 chỉ khi `repeating` và `SUBSCRIPTION`); item trả thêm `stripeCouponId`, `stripePromotionCodeId`. Mã `STRIPE_DISCOUNT` tạo Stripe Coupon + PromotionCode trước khi ghi DB (PromotionCode gắn Coupon qua `promotion[type]=coupon` + `promotion[coupon]`, bắt buộc từ Stripe API `2025-09-30.clover`); DB lỗi thì tắt PromotionCode vừa tạo. Sau khi tạo chỉ được đổi `isActive` (`422 PROMO_CODE_TYPE_MISMATCH` nếu sửa `creditAmount`/`maxRedemptions`/`expiresAt`); bật/tắt đồng bộ Stripe trước, commit DB lỗi thì trả Stripe về trạng thái cũ. Lỗi: `409 PROMO_CODE_ALREADY_EXISTS` (kể cả khi Stripe báo trùng mã), `503 PROMO_CODE_STRIPE_SYNC_FAILED`. |
| `GET` | `/api/v1/admin/rooms/live` | `FR-609` | `DONE` — Danh sách phòng đang `ACTIVE` toàn sàn (Host, sĩ số Redis, ngôn ngữ TTS, thời lượng). |
| `POST` | `/api/v1/admin/rooms/{roomId}/force-end` | `FR-609` | `DONE` — Đóng khẩn cấp phòng đang chạy (`reason`), flush giây lẻ cuối cùng & ghi Audit Log. |
| `GET`/`PUT` | `/api/v1/admin/ai-providers/killswitch` | `FR-609` | `DONE` — Xem lỗi `5xx` & bật/tắt **Kill-switch Fallback `Text-only`** (`ai:provider:killswitch`) áp dụng tức thì trong `RealtimeTtsPipeline`. |
| `GET`/`PUT` | `/api/v1/admin/system/banner` | `FR-609` | `DONE` — Bật/tắt banner thông báo bảo trì/sự cố toàn sàn lưu trên Redis (đọc qua public `GET /api/v1/health/banner`). |
| `GET` | `/api/v1/admin/system/workers` | `FR-609` | `DONE` — Xem sức khỏe background workers (`failedTranscriptExports`, `pendingBillingJournals`, `inflightBillingJournals`, `redisOk`). |
| `GET` | `/api/v1/admin/audit-logs` | `FR-609` | `DONE` — Tra cứu nhật ký kiểm toán bất biến `admin_audit_logs` (lọc theo `adminId`, `action`, `targetType`, thời gian). |
| `GET` | `/api/v1/admin/audit-logs/export` | `FR-609` | `DONE` — Xuất CSV UTF-8 BOM nhật ký kiểm toán `admin_audit_logs` theo bộ lọc thời gian/hành động. |

---

## 3. Đặc tả Giao thức WebSocket & JSON Payload Schemas

### 3.1. Luồng 1: Speaker Ingest WebSocket (`FastAPI` trên ECS Fargate)
- **Endpoint**: `wss://stream.domain.com/ws/v1/rooms/{roomId}/ingest?token={speakerJwt}&lastCommittedSeq={seq}`
- **Chiều Client -> Server**:
  - **Binary Frame**: Khung âm thanh 16-byte Header + PCM/Opus Payload (như đã định nghĩa tại mục 3.1 của `DOC-03-SAD`; hiện tại server chỉ chấp nhận `codec = 1` PCM 16kHz và từ chối `codec = 2` Opus cho đến khi có Opus decoder phía server).
  - **Text Control Frame**: `{"type": "END_OF_SPEECH"}` hoặc `{"type": "PING"}`.
  - **Đánh số `seq_id`**: `seq` tăng đơn điệu theo phòng, liên tục qua Pause/Resume, reload và bật lại mic. Một client mới khởi tạo **chưa gửi frame nào** cho tới khi nhận `STREAM_ACK` đầu tiên: frame thu được trước đó được giữ lại chưa đánh số (tối đa bằng dung lượng ring buffer, đầy thì bỏ frame cũ nhất), rồi đánh số tiếp từ `lastReceivedSeq + 1` và gửi theo đúng thứ tự (kể cả `END_OF_SPEECH` nằm giữa). Server coi frame có `seq ≤ last_received_seq` là bản trùng và bỏ qua.
  - **Bù âm thanh tồn đọng sau khi kết nối lại** *(`EP09-S7` Phase 1, `03` mục 2.6)*: khi socket mở lại, frame live mới được giữ chưa đánh số tới `STREAM_ACK` đầu tiên để phần tồn đọng luôn đi trước. Tồn đọng `≤ 2 giây` gửi thẳng vào luồng live; `> 2 giây` thì client gửi `{"type": "BACKFILL_START", "backfillId": "bf_...", "fromSeq": 1421, "toSeq": 2260, "frameCount": 610}`, sau đó các Binary Frame tồn đọng mang cờ `backfill` (`flags` bit `2`) theo nhịp `1×` thời gian thực xen kẽ frame live, và kết thúc bằng `{"type": "BACKFILL_END", "backfillId": "bf_..."}`. Mỗi phiên ingest chỉ có 1 luồng bù tại một thời điểm. Vì luồng bù không tính cước, server chỉ nhận khoảng nằm trong một **khoảng mất kết nối đã ghi nhận** (`03` mục 2.6.4): bắt đầu ngay sau frame live cuối, kết thúc trước frame live đầu của phiên mới, độ rộng theo `seq` không vượt thời gian offline thực, tối đa `1.800 + 300` frame đưa vào STT mỗi khoảng; frame đã chốt `Final` trước khi rớt mạng được bỏ qua (không phiên âm lại). Lỗi frame bù tính vào bộ đếm frame lỗi (`20` lần liên tiếp → đóng socket). Khi phòng `PAUSED`, client ngừng ghi đệm (âm thanh lúc tạm dừng không bao giờ được bù).
  - **Chính sách kết nối lại**: thử ngay khi socket đóng, rồi thêm 4 lần mỗi `5s` (thử ngay khi có `online`/`visible`); sau 5 lần thất bại hiện popup *"Mất kết nối âm thanh"* và tiếp tục thử nền mỗi `15s`. `4401` làm mới token, không tính lượt; `4403`/`4404`/`4409`/`4410` dừng hẳn. Với `4409` (phòng không `ACTIVE`), client **giữ** tồn đọng và báo cho trang đọc lại phòng: `PAUSED` thì giữ để bù sau `RESUME`, `ENDED` thì bỏ và báo Host.
  - **Một Speaker mỗi phòng, kết nối mới nhất thắng**: lock `room:{roomId}:ingest_owner` (TTL `15s`, gia hạn mỗi nhịp `STREAM_ACK`; gia hạn và nhả lock đều so chủ sở hữu rồi mới `EXPIRE`/`DEL` trong cùng một script Lua, để phiên cũ không bao giờ gia hạn hay xoá lock mà kết nối mới vừa giành). Kết nối ingest mới của Host luôn giành lock (Host reconnect sau sự cố mạng không phải đợi server phát hiện socket cũ đã chết); phiên cũ thấy mất lock ở lần gia hạn kế tiếp (`≤ 500ms`), đánh dấu superseded (không chạy lại `release_room` hay flush final đè lên phiên mới) và tự đóng với mã `4410`. Mọi `websocket.close()` phía server đều đi qua `_send_lock` cùng với `send_json()`, và nếu handshake thất bại sau khi đã giành lock thì server luôn giải phóng cả `ingest_owner` lẫn `billing_session`. Client nhận `4410` dừng hẳn, không thử lại, để hai tab không giành lock qua lại.
- **Chiều Server -> Client (Text JSON Frame)**:

```json
// 1. Xác nhận ACK ngay lúc handshake và định kỳ mỗi 500ms để đồng bộ seq & phục vụ Failover (< 300ms timeout)
{
  "event": "STREAM_ACK",
  "lastReceivedSeq": 1420,
  "lastCommittedSeq": 1395
}

// 1b. Phản hồi PING/PONG & thông báo lỗi giao thức / bộ đệm Redis (EP05-S3)
{ "event": "PONG", "ts": 1764325200123 }
{ "event": "ERROR", "code": "INVALID_AUDIO_FRAME", "message": "..." }

// 1c. Tự động tạm dừng sau 15 phút im lặng liên tục (TASK-AUD-08, đóng socket mã 4408)
//     Backend phát event + reason/code + message chẩn đoán tiếng Anh; Frontend dịch sang ngôn ngữ UI qua `src/lib/errors/`.
{
  "event": "ROOM_AUTO_PAUSED",
  "reason": "SILENCE_TIMEOUT",
  "message": "Room auto-paused after 15 minutes of silence to protect wallet balance."
}

// 1d. Luồng bù âm thanh tồn đọng (EP09-S7 Phase 1 — 03 mục 2.6). BACKFILL_ACK gửi mỗi 500ms cùng nhịp STREAM_ACK;
//     client chỉ xoá frame bù có seq <= committedSeq. BACKFILL_DONE gửi sau câu Final cuối của luồng bù
//     (không chặn vòng nhận frame live). Nếu phiên Transcribe bù lỗi giữa chừng, server gửi ERROR
//     STT_STREAM_ERROR kèm backfillId + committedSeq thay cho BACKFILL_DONE; client giữ phần chưa chốt và thử lại
//     sau 5s (tối đa 3 lần, sau đó báo khoảng âm thanh bị mất).
{ "event": "BACKFILL_ACK", "backfillId": "bf_...", "committedSeq": 1880 }
{ "event": "BACKFILL_DONE", "backfillId": "bf_...", "fromSeq": 1421, "toSeq": 2260, "segmentCount": 9, "backfillVersion": 3 }
{ "event": "ERROR", "code": "STT_STREAM_ERROR", "message": "...", "backfillId": "bf_...", "committedSeq": 1880 }
// Thử lại sau (giữ tồn đọng): STT_STREAM_ERROR (cả khi không mở được phiên bù), BACKFILL_ALREADY_ACTIVE,
// ROOM_NOT_ACTIVE (phòng không ACTIVE: giữ tới RESUME), UNKNOWN_CONTROL_TYPE (server cũ khi rolling deploy).
// Bỏ job & báo khoảng âm thanh bị mất: INVALID_BACKFILL_START, BACKFILL_OUT_OF_RANGE (khoảng/frame ngoài khoảng
// mất kết nối hoặc ngoài [fromSeq, toSeq]), BACKFILL_BUDGET_EXHAUSTED, BACKFILL_FRAME_LIMIT (nhiều frame hơn frameCount),
// BACKFILL_ID_MISMATCH, BACKFILL_NOT_ACTIVE.
{ "event": "ERROR", "code": "BACKFILL_OUT_OF_RANGE", "message": "..." }

// 2. Yêu cầu chuyển giao kết nối không gián đoạn khi Scale-in / Rolling Update (FR-602, EP09-S1)
//    Task đang drain đợi câu hiện tại chốt Final (tối đa 8s), flush billing rồi gửi PREPARE_HANDOVER.
//    Client giữ kết nối cũ, mở kết nối mới; khi nhận STREAM_ACK đầu tiên trên kết nối mới thì đóng
//    kết nối cũ (1000). Trong lúc Task draining, kết nối WS mới và /subscribe đang mở bị đóng với mã 1012.
{
  "event": "PREPARE_HANDOVER",
  "resumeFromSeq": 1450,
  "reason": "TASK_DRAINING"
}

// 3. Phụ đề gốc realtime từ Amazon Transcribe Streaming hiển thị ngay ở ô Source cho Host (EP06-S1)
{
  "event": "SOURCE_TRANSCRIPT",
  "segmentId": "seg_00042",
  "seqStart": 1400,
  "seqEnd": 1435,
  "isFinal": false,
  "sourceLang": "vi-VN",
  "text": "Xin chào mọi người",
  "startTimeMs": 140000,
  "endTimeMs": 143500,
  "ts": 1700000001000
}

// 4. Cập nhật số dư Credit 3 ngăn & cảnh báo trực tiếp cho Host mỗi giây (FR-504, FR-507)
{
  "event": "BILLING_TICK",
  "totalCredits": 420.50,
  "buckets": { "promo": 0.00, "plan": 120.50, "topup": 300.00 },
  "sessionCreditsUsed": 185.20,
  "burnRatePerMinCredits": 15.00,
  "estimatedRemainingMinutes": 28.0, // number | null (null khi burnRatePerMinCredits == 0)
  "warningLevel": "NONE" // "NONE" | "LOW_BALANCE_WARNING" | "GRACEFUL_DEGRADATION" | "QUOTA_EXHAUSTED"
}

// 5. Cảnh báo hạ cấp TTS & đóng phòng do hết hạn mức (dịch trên Frontend theo `event` + `reason`)
{
  "event": "GRACEFUL_DEGRADATION",
  "roomId": "rm_...",
  "reason": "LOW_BALANCE",
  "message": "Credit balance below 1 minute. TTS audio paused; text subtitles remain active."
}
{
  "event": "QUOTA_EXHAUSTED",
  "roomId": "rm_...",
  "reason": "ZERO_CREDITS", // "ZERO_CREDITS" | "DURATION_LIMIT"
  "message": "Credit balance exhausted (0.00 Cr). Room closed safely."
}
```

### 3.2. Luồng 2: Listener Fan-out qua Backend WebSocket & AWS AppSync Events
- **Backend Subscribe Endpoint (`EP06-S4`)**: `WS /ws/v1/rooms/{roomId}/subscribe?token={jwt}&lang={langCode}[&afterSeq={seq}]` (hỗ trợ Ephemeral Listener JWT hoặc Host JWT; từ chối `4409` nếu phòng đã `ENDED` hoặc `listener_id` vượt giới hạn `2` kết nối đồng thời; Listener JWT bắt buộc phải còn active trong Redis `room:{roomId}:listeners` với TTL `90s` — từ chối `4403` nếu chưa active/hết hạn, `4503` nếu Redis lỗi lúc handshake, và re-check mỗi `30s` khi đang kết nối để tự đóng `4403` nếu ngừng heartbeat; mỗi lần gửi JSON qua socket có timeout `10s` để socket bị treo fail-fast và nhả `send_lock`/slot hub thay vì chặn vòng re-check; validate `lang` theo `room.target_languages`). Endpoint chạy được trên **mọi** ECS Task nhờ Room Subtitle Bus (Redis Pub/Sub + `room:{roomId}:transcript_log`, xem `03-system-architecture-and-techstack.md` mục 2.4).
  - `afterSeq` (tuỳ chọn): `seqStart` lớn nhất của câu `Final` client đã có. Khi có, server lấy bù các câu `Final` có `seqStart > afterSeq` (tối đa `500`) trước khi vào luồng realtime. Bỏ trống khi vào phòng lần đầu (client hydrate lịch sử qua REST `GET /transcripts`).
  - Server -> Client:
    - `{"event": "SUBSCRIBED", "roomId": "...", "lang": "...", "lastSeq": 1400, "catchUpCount": 12, "speakerStatus": "ONLINE", "backfillVersion": 2, "roomStatus": "ACTIVE"}` — `catchUpCount` chỉ có mặt khi handshake thực hiện lấy bù thành công (không gửi khi vào lần đầu hoặc khi đọc Redis lấy bù lỗi để client tự hydrate qua REST); `speakerStatus` (`ONLINE` | `RECONNECTING`, `03` mục 2.6.5) là trạng thái ban đầu của banner Diễn giả; `backfillVersion` (`0` nếu chưa bù lần nào): giá trị đầu tiên client nhận chỉ là mốc, về sau lớn hơn giá trị đã biết → hydrate lại toàn bộ lịch sử qua REST để lấy các câu bù đã lỡ. `roomStatus` (trạng thái phòng live trong Redis, bỏ trống nếu chưa có) nhắc lại `ROOM_STATE_CHANGED` mà client có thể đã lỡ lúc mất kết nối. Đọc Redis lỗi thì server bỏ cả `speakerStatus`, `backfillVersion` lẫn `roomStatus`.
    - `SUBTITLE_SEGMENT` (realtime) hoặc `SUBTITLE_SEGMENT` kèm `"replay": true` (câu lấy bù, luôn `isFinal: true`, không có `ttsAudioUrl`). Câu `Final` dịch lỗi (`translatedText` rỗng/`null`) được FE fallback hiển thị bằng `sourceText`.
    - `{"event": "CATCHUP_TRUNCATED", "nextAfterSeq": 5300}`: còn câu chưa lấy bù, client tải tiếp qua REST `GET /transcripts?afterSeq=5300`.
    - *(`EP09-S7`)* `SUBTITLE_SEGMENT` kèm `"backfill": true` (câu bổ sung từ âm thanh Diễn giả nói lúc mất kết nối: luôn `isFinal: true`, không có `ttsAudioUrl`; client chèn theo `seqStart` kèm nhãn *"bổ sung"*), `{"event": "BACKFILL_COMPLETED", "backfillVersion": 3}` (lớn hơn mốc → hydrate lại toàn bộ lịch sử) và `{"event": "SPEAKER_STATUS", "roomId": "...", "status": "RECONNECTING" | "ONLINE"}` (hiện/ẩn banner *"Diễn giả hiện chưa kết nối"*; gửi khi trạng thái đổi, lần đầu Task thấy phòng và gửi lại mỗi `15s`; client cũng tự về `ONLINE` khi nhận câu phụ đề live).
    - `{"event": "ROOM_STATE_CHANGED", "roomId": "...", "status": "PAUSED" | "ACTIVE", "action": "PAUSE" | "RESUME" | "START", "totalDurationSec": 1200, "reason": "SPEAKER_OFFLINE"}` — phòng đổi trạng thái; `totalDurationSec` chỉ có khi `PAUSE`, `reason` chỉ có khi hệ thống tự chuyển (`SPEAKER_OFFLINE`: Diễn giả offline quá `15 phút`, `03` mục 2.6.5). Listener hiện thông báo tạm dừng (kèm lý do nếu có) và ẩn khi phòng `ACTIVE` lại (theo sự kiện này hoặc `SUBSCRIBED.roomStatus`).
    - `PONG`, hoặc `{"event": "ERROR", "code": "UNSUPPORTED_LANGUAGE", ...}`.
  - Client -> Server: `{"type": "SWITCH_LANG", "lang": "..."}` (chuyển kênh tức thời không ngắt WS; client hydrate lại lịch sử ngôn ngữ mới qua REST) và `{"type": "PING"}` mỗi `20s` (không nhận frame nào trong `45s` → client chủ động reconnect).
  - Client luôn gộp câu theo `segmentId` (server có thể gửi trùng) và reconnect **không giới hạn số lần** với backoff full jitter (trần `10s`), kèm `afterSeq` mới nhất.
  - **Mã đóng WebSocket**:

| Mã | Ý nghĩa | Hành vi client |
| :---: | :--- | :--- |
| `1013` | Listener quá chậm, hàng đợi đầy câu `Final` | Reconnect ngay kèm `afterSeq` |
| `4401` | Token không hợp lệ / hết hạn | Làm mới token một lần rồi nối lại; vẫn lỗi → yêu cầu tham gia lại |
| `4403` | Không có quyền với phòng hoặc phiên Listener chưa active / đã hết hạn heartbeat (`> 90s`) | Dừng, báo lỗi |
| `4404` | Không tìm thấy phòng | Dừng, báo lỗi |
| `4409` | Phòng đã `ENDED` hoặc `listener_id` vượt giới hạn `2` kết nối đồng thời | Dừng, tải bản chốt qua REST/S3 (khi phòng đã kết thúc) |
| Khác (`1001`, `1006`, `4503`…) | Sự cố tạm thời (deploy, Task chết, mạng, Redis presence tạm thời không khả dụng lúc handshake) | Reconnect kèm `afterSeq` |
- **AppSync Topic Kênh Ngôn ngữ**: `/rooms/{roomId}/{channelSecret}/lang/{langCode}` (và `/rooms/{roomId}/{channelSecret}/control` cho sự kiện phòng)
- **Payload Bản tin Phụ đề & Âm thanh (`SUBTITLE_EVENT`)**:

```json
{
  "event": "SUBTITLE_SEGMENT",
  "roomId": "rm_01J9X...",
  "segmentId": "seg_00042",
  "speakerId": "usr_host_01",
  "speakerName": "Dr. Alex",
  "seqStart": 1400,
  "seqEnd": 1435,
  "startTimeMs": 140000,
  "endTimeMs": 143500,
  "isFinal": true,
  "sourceLang": "en-US",
  "sourceText": "We decided to migrate our database to a serverless NoSQL architecture.",
  "targetLang": "vi-VN",
  "translatedText": "Chúng tôi đã quyết định chuyển đổi cơ sở dữ liệu sang kiến trúc NoSQL không máy chủ.",
  "ttsAudioUrl": "https://cdn.domain.com/tts/rm_01J9X/seg_00042_vi-VN.mp3"
}
```
> **Lưu ý**: Khi `isFinal == false` (câu đang nói dở), `ttsAudioUrl` luôn là `null`. Khi `isFinal == true` và ngôn ngữ đó có người bật loa (`tts_count > 0`), `ttsAudioUrl` sẽ chứa đường dẫn CloudFront CDN để Client đưa vào hàng đợi phát âm thanh thích ứng (`FR-405`).

> **Mốc thời gian hiển thị của câu (`startTimeMs` / `endTimeMs`)**:
> - Là số mili-giây **kể từ lúc phiên bắt đầu** (`rooms.started_at`, lần `START` đầu tiên), tính theo dòng thời gian thực của buổi họp nên **bao gồm cả thời gian `PAUSE`** — khớp với bản ghi hình/ghi âm của buổi họp.
> - **Server tính**, client không tự trừ: `startTimeMs = timestamp_ms(frame đầu của câu) + clockSkewMs − started_at`, với `clockSkewMs` duy trì trên cửa sổ trượt 60 frame (`SKEW_WINDOW_SIZE = 60`) của phiên ingest hiện tại (`min(server_receive_ms − frame.timestamp_ms)` loại bỏ độ trễ mạng; tính lại mỗi phiên vì Host có thể nối lại từ máy khác). Từ chối timestamp giả mạo vượt tương lai `> 24h` so với đồng hồ server, và chặn nhiễu nhảy skew đột ngột `> 60s` theo cả hai chiều tiến/lùi (`abs(sample - current_skew) > MAX_SKEW_JUMP_MS` — chỉ neo lại sau `3` lần liên tiếp, nhiễu lẻ được neo về `server_received_ms - skew_ms`). Lý do: `timestamp_ms` là đồng hồ máy Host còn `started_at` là đồng hồ server, trừ trực tiếp sẽ lệch theo độ lệch đồng hồ của máy Host. Kết quả âm được chặn về `0`. Câu bù (`backfill`, `03` mục 2.6) dùng cùng công thức nên vẫn đúng thời điểm Diễn giả đã nói.
> - Có mặt ở `SOURCE_TRANSCRIPT`, `SUBTITLE_SEGMENT` (kể cả `replay`/`backfill`), `GET /rooms/{roomId}/transcripts`, `GET /shared/{token}/transcripts`, `transcript_log` và `master.json`; `.srt`/`.vtt`, `.txt` và mốc `[mm:ss]` của Tóm tắt AI đều suy ra từ đây.
> **Câu bổ sung (`backfill`)**: câu dịch từ âm thanh Diễn giả nói lúc mất kết nối mang `"backfill": true` ở `SUBTITLE_SEGMENT`, REST `GET /transcripts` (mặc định `false`) và từng phần tử `segments` của `master.json` (chỉ ghi khi `true`). UI `SCR-03`/`SCR-04` gắn nhãn *"bổ sung"* cho câu này.
>
> - **UI** (`SCR-03` ô Source và Target, `SCR-04`, `SCR-05`, `SCR-07`) hiển thị `startTimeMs` dạng `mm:ss` (dưới 1 giờ) hoặc `h:mm:ss` (từ 1 giờ), ví dụ `02:20`, `1:05:09`; **không** hiển thị giờ hệ thống từ `ts`. `ts` (epoch ms) chỉ dùng cho log/chẩn đoán.

### 3.3. Cấu trúc JSON Lưu trữ Bản dịch Chuẩn trên S3 (`master.json`)
Được tạo bởi `workers/transcript_export_worker.py` sau khi phòng kết thúc (`END_ROOM` ghi outbox `room_transcripts.export_status = PENDING`, xem `03` mục 2.5):

```json
{
  "roomId": "rm_01J9X...",
  "title": "Hội thảo Kiến trúc Đám mây 2026",
  "sourceLang": "en-US",
  "targetLangs": ["vi-VN", "ja-JP"],
  "startedAt": "2026-11-09T14:00:00Z",
  "endedAt": "2026-11-09T15:30:00Z",
  "totalSegments": 342,
  "segments": [
    {
      "segmentId": "seg_00001",
      "seqStart": 1,
      "seqEnd": 28,
      "ts": 1731160800500,
      "startTimeMs": 0,
      "endTimeMs": 2800,
      "speakerName": "Dr. Alex",
      "sourceText": "Welcome everyone to our cloud architecture session.",
      "translations": {
        "vi-VN": "Chào mừng mọi người đến với buổi chia sẻ về kiến trúc đám mây của chúng tôi.",
        "ja-JP": "クラウドアーキテクチャセッションへようこそ。"
      }
    }
  ]
}
```

### 3.4. Cấu trúc JSON Bản Tóm tắt AI trên S3 (`transcripts/{roomId}/summary/{generationId}.json` — `FR-407`)
Được tạo bởi `services/ai_summary_service.py` (gọi **Amazon Bedrock** qua `integrations/bedrock.py`) khi Host bấm nút *"Tóm tắt AI"*:

```json
{
  "roomId": "rm_01J9X...",
  "generatedAt": "2026-11-19T15:32:10Z",
  "modelId": "global.anthropic.claude-haiku-4-5-20251001-v1:0",
  "creditsCharged": "25.00",
  "summariesByLang": {
    "vi-VN": {
      "overview": "Buổi hội thảo tập trung vào thiết kế kiến trúc dịch thuật realtime trên AWS Single-AZ kết hợp PostgreSQL 16 (ACID) và ElastiCache Redis để tối ưu độ trễ < 500ms và kiểm soát trừ Credit theo từng giây.",
      "keyTakeaways": [
        {
          "timestamp": "02:15",
          "topic": "Tính toàn vẹn ACID với PostgreSQL 16 & Ví Credit 3 ngăn",
          "summary": "Áp dụng transaction nguyên tử theo thứ tự Promo -> Plan -> Top-up cùng sổ cái usage_ledger và credit_ledger."
        },
        {
          "timestamp": "18:40",
          "topic": "Kiến trúc Single-AZ kết hợp Redis Ring Buffer",
          "summary": "Giữ toàn bộ ECS Worker và Redis trong 1 Availability Zone để đạt độ trễ < 1ms và không tốn phí băng thông chéo AZ."
        }
      ],
      "actionItems": [
        "Hoàn thiện bộ tài liệu đặc tả API và giao thức WebSocket.",
        "Triển khai hạ tầng Terraform và kiểm thử chịu tải với 1.000 kết nối người nghe."
      ]
    },
    "en-US": {
      "overview": "The session focused on realtime translation architecture on AWS Single-AZ combining PostgreSQL 16 (ACID) and Redis...",
      "keyTakeaways": [],
      "actionItems": []
    }
  }
}
```

---

## 4. Danh mục Màn hình Giao diện (`Next.js App Router UI/UX Screens`)

### 4.1. Đa ngôn ngữ Giao diện (`i18n: vi / en`)

- **Ngôn ngữ hỗ trợ**: `"vi"` (mặc định) và `"en"`, tương thích hoàn toàn với static export (`output: "export"`, không dùng URL prefix hay Next.js Middleware để giữ nguyên link chia sẻ phòng `/r/[roomCode]`, QR code và Stripe redirect URLs).
- **Lưu trữ & Hydration**: Lưu lựa chọn người dùng trong `localStorage` (`"voicebridge.locale"`), đồng bộ đa tab qua sự kiện `storage` và cập nhật `<html lang>`. Render ban đầu luôn dùng `"vi"` để tránh hydration mismatch và chỉ hydrate `"en"` trong `useEffect` (không tự động chuyển theo `navigator.language`).
- **Kiến trúc (`apps/web/src/lib/i18n/`)**: Zero-dependency gồm `types.ts`, `locale-store.ts` (`getCurrentLocale` dùng được cả ngoài React), `translate.ts` (interpolation `{param}` + fallback về `"vi"`), `provider.tsx` (`<I18nProvider>`, `useI18n()`, `useDomainTranslator()`), và từ điển tách theo domain (`messages/{common,rooms,dashboard,auth,profile,billing,marketing,home}.ts`; `home.ts` chứa toàn bộ copy của landing `/`).
- **Tích hợp Error Registry & Format**: `ERROR_MESSAGES_VI` / `ERROR_MESSAGES_EN` (`lib/errors/error-messages.ts`) và `formatDate` / `formatDateTime` (`lib/utils.ts`) tự đọc `getCurrentLocale()`. Bộ chuyển `VI | EN` (`LanguageSwitcher`) đặt ở `SiteFooter`, `DashboardHeader`, và `(auth)/layout.tsx`.
- **Tiến độ triển khai**: PR 1 (Core engine + EN error registry + shell switcher `SiteFooter`/`DashboardHeader`/`AuthLayout`) `DONE`; PR 2–4 (Rooms/Dashboard, Auth/Profile/Settings, Billing/Marketing) `IN_PROGRESS`.

### 4.2. Chi tiết 7 Màn hình chính & Admin Portal

Hệ thống Web App (`apps/web`) bao gồm **7 màn hình chính** được thiết kế tối ưu cho cả Desktop và Mobile:

| Mã MH | Đường dẫn (`Route`) | Đối tượng | Trạng thái | Các thành phần giao diện cốt lõi (UI Components) |
| :--- | :--- | :---: | :---: | :--- |
| **SCR-01** | `/login`, `/register`, `/verify-otp`, `/forgot-password`, `/reset-password` | Host | `DONE` *(Email/OTP)* | - Form đăng nhập / đăng ký (`PasswordMeter`), xác thực OTP 6 số (`OtpInput6`), quên & đặt lại mật khẩu kết nối đầy đủ Backend Cognito API + Silent Refresh.<br>- Nút Google/Apple SSO (`SocialSsoButtons`) đã có UI, chờ nối OAuth2 (`EP02-S4`). |
| **SCR-02** | `/dashboard` | Host | `DONE` | - Đã nối dữ liệu thật (`GET /users/me`, `GET /credit-packs`, `GET/POST /rooms`), hiển thị ví 3 ngăn (`WalletCard`), tạo phòng kèm passcode (`PRO+`) & tự chuyển Host vào phòng vừa tạo (`/dashboard/rooms/{roomId}`, Lobby `IDLE` có Mic Check và nút QR chia sẻ). |
| **SCR-03** | `/dashboard/rooms/[roomId]` | Host / Speaker | `DONE` *(Room Control, Config Lock, Dual Audio Input Mic/Tab, Streaming STT + Parallel N-Language MT -> Source/Target Panes, AppSync Fan-out, Multi-Provider TTS, Live `BILLING_TICK` Meter & Quota Protection `EP07-S3` Done)* | **Màn hình Điều khiển & Phát biểu Trực tiếp**:<br>- **Đã có (`EP04-S2..S4`, `EP05-S1..S3`, `EP06-S1..S5`, `EP07-S1..S3`)**: Bố cục **Sidebar điều khiển trái** (khối `Phiên` gồm timer + nút `START`/`PAUSE`/`RESUME`/`END`, khối `Audio`, khối `Telemetry` gồm sĩ số, burn rate, đồng hồ Credit từng giây `BILLING_TICK` hiển thị số dư 3 ngăn + đã dùng + ước tính còn lại, khối `Cấu hình`, khối `Chia sẻ` QR) + **vùng chính** (Top Bar 1 hàng: back, title, status, mã phòng, mode + khung transcript). `HostMicPanel` variant `sidebar` hỗ trợ chọn nguồn **Micro** (`getUserMedia`) hoặc **Tab trình duyệt** (`getDisplayMedia`), tự kết nối WS khi `START`; `START`/`RESUME` tự khởi động thu âm theo nguồn đã chọn ngay trong cú click (mở hộp chọn Tab/quyền Micro, bỏ qua nếu đang thu), hủy/lỗi thu âm không chặn chuyển trạng thái phòng và Host thử lại bằng nút trong panel, Mic Check local `0 Cr` ở `IDLE`, `WS /ws/v1/rooms/{roomId}/ingest`, Ring Buffer 5s, ACK 500ms, Silence Auto-Pause 15p), bảo vệ cạn Credit (`< 5p` cảnh báo + `QuickTopupModal` mở Stripe tab mới không ngắt WS, chỉ khi `checkoutUrl` là `https://checkout.stripe.com` hoặc cùng origin (`isSafeStripeCheckoutUrl`), nếu không thì báo lỗi và giữ modal, `< 1p` `GRACEFUL_DEGRADATION` tắt TTS giữ phụ đề, `0 Cr / FREE 15p` `QUOTA_EXHAUSTED` chốt câu cuối & đóng phòng an toàn `4402`), Streaming STT (`integrations/transcribe.py`) đẩy `SOURCE_TRANSCRIPT` vào ô **Source** + Parallel N-Language MT (`integrations/translate.py` + `PartialTranslationDebouncer` `>= 1s` và `>= 3` từ mới, ngân sách `3x` độ dài câu; ký tự MT Final/Partial chỉ ghi nhận vào AWS COGS, phòng `LIVE` tính cước theo thời lượng `5.00 Cr/phút + 2.00 Cr/phút/ngôn ngữ thêm`) đẩy `SUBTITLE_SEGMENT` realtime vào ô **Target** kèm `ttsAudioUrl` thật (Polly/Azure Speech qua `RealtimeTtsPipeline`, chỉ tổng hợp khi `tts_count > 0`) fan-out tới Listener qua `/subscribe` (và AppSync Events khi đã cấu hình, xem `03` mục 2.4), cấu hình ngôn ngữ đích & quyền tải biên bản luôn hiển thị trong sidebar và chỉ sửa được ở `IDLE` (khóa kèm badge `Đã khóa sau khi bắt đầu` sau `START`), khung `LiveTranscriptFeed` chia đôi **50/50 split-screen (`Source` trái \| `Target` phải)**, Modal Chia sẻ QR, chính sách kết nối lại ingest (`03` mục 2.6.2: 5 lần tự thử rồi `OFFLINE` thử nền `15s`) với banner *"Đang kết nối lại luồng âm thanh…"*, ô *"Mất kết nối âm thanh"* có nút **Thử lại ngay** (tự ẩn khi nối lại) và nút **Kết nối lại** khi client dừng ở `ERROR`.<br>- **Còn lại (`EP04-S5`, `EP09-S7`)**: Co-Host Speakers (`BUSINESS+`), hiển thị âm thanh đã giữ `x:xx / 3:00` trong banner/popup, nút Tạm dừng phòng, toast bổ sung âm thanh và cảnh báo `beforeunload` khi còn âm thanh tồn đọng (`03` mục 2.6). |
| **SCR-04** | `/r/[roomCode]` | Listener (Mobile / Web) | `IN_PROGRESS` *(Guest Join, Consent, Presence, Live Subtitles Fan-out, Instant Lang Switch, History Sync & Multi-Provider TTS Audio Queue Done; còn Co-Host/White-label ở `EP04-S5`)* | **Màn hình Người nghe (Không cần đăng nhập)**:<br>- **Đã có (`EP04-S3`, `EP06-S3..S4`)**: Form join, banner AI Consent 1 dòng (`FR-107`), Ephemeral JWT 4h, bật/tắt TTS demand (tự tắt khi đổi sang ngôn ngữ không hỗ trợ TTS) & heartbeat 15s (cộng thêm gửi heartbeat ngay khi `document` `visibilitychange` chuyển về `"visible"` để tab mobile/nền khôi phục presence tức thì), `SubtitleSubscriber` (`WS /ws/v1/rooms/{roomId}/subscribe`) nhận phụ đề realtime + đổi ngôn ngữ tức thời (`SWITCH_LANG`) + đồng bộ lịch sử `GET /rooms/{id}/transcripts` khi vào muộn/F5, giao diện full-viewport với `LiveTranscriptFeed` chia đôi **50/50 split-screen (`Source` trái \| `Target` phải)** và nút chuyển `Song ngữ` / `Chỉ bản dịch`, `AdaptiveAudioQueue` phát `ttsAudioUrl` tuần tự (tăng tốc `1.2x` khi hàng đợi dồn và áp dụng lại `playbackRate` sau khi gán `audio.src`, `FR-405`).<br>- **Tải biên bản (`FR-406`)**: Khi phòng kết thúc, nếu Host bật `allowListenerDownload`, trang đọc lại `GET /rooms/{roomId}` bằng Ephemeral JWT và hiện nút tải (ngôn ngữ phụ đề gồm cả ngôn ngữ nguồn). Khi `PENDING`, trang hiện trạng thái kèm nút *"Kiểm tra lại"* và tự đọc lại như `SCR-05`. Host không bật quyền tải, hoặc biên bản ở `FAILED`/`DELETED`/`NONE`, thì không hiện gì (lời giải thích các trạng thái này viết cho Host).<br>- **Diễn giả mất kết nối (`EP09-S7`)**: banner *"Diễn giả hiện chưa kết nối"* theo `SUBSCRIBED.speakerStatus` + `SPEAKER_STATUS` (tự ẩn khi có câu phụ đề live); câu bổ sung (`backfill`) chèn đúng vị trí theo `seqStart` kèm nhãn *"bổ sung"*; `backfillVersion` mới hơn mốc (ở `SUBSCRIBED` hoặc `BACKFILL_COMPLETED`) → hydrate lại toàn bộ lịch sử qua REST; `ROOM_STATE_CHANGED` / `SUBSCRIBED.roomStatus` hiện thông báo tạm dừng (riêng lý do `SPEAKER_OFFLINE`) và ẩn khi phòng `ACTIVE` lại (`03` mục 2.6.5).<br>- **Còn lại (`EP04-S5`)**: Branding/White-label. |
| **SCR-05** | `/dashboard/rooms/[roomId]/history` | Host | `DONE` *(Full Transcript, tải file, xóa biên bản, Chia sẻ `EP08-S5`, AI Summary & Session Analytics Tab 3 Done)* | **Màn hình Chi tiết Lịch sử Dịch, Tải xuống, AI Summary & Analytics**:<br>- **Đã có**: Dashboard mở phòng `ENDED` thẳng vào màn hình này, `SCR-03` có nút *"Xem biên bản và tải xuống"* khi phòng đã kết thúc. Đầu trang hiện tên phòng, mã phòng, giờ kết thúc, thời lượng, Credit đã dùng và nhãn `transcriptStatus`. `PENDING` / `FAILED` / `DELETED` / `NONE` hiện lời giải thích. Khi `transcriptStatus == PENDING` hoặc `summaryStatus == PROCESSING`, trang tự đọc lại phòng mỗi `5s` (tối đa 24 lần, khoảng 2 phút) và có nút *"Kiểm tra lại"* (hiện spinner khi đang đọc, lỗi hiện ngay trên trang). Câu biên bản đọc được khi `PENDING` (Redis) và `READY` (S3). Nút tải hiện đủ 5 định dạng; định dạng ngoài `exportFormats` của gói hiện tại có biểu tượng khóa nhưng vẫn bấm được, vì bản chụp `export_formats` lúc `END_ROOM` có thể vẫn cho phép, server quyết định (`403 UPGRADE_REQUIRED`). `srt`/`vtt` tải theo ngôn ngữ phụ đề chọn trong danh sách gồm các ngôn ngữ đích và ngôn ngữ nguồn (phụ đề cùng ngôn ngữ người nói). Nút **Xóa biên bản** (khi `PENDING`/`READY`/`FAILED`) mở hộp thoại xác nhận, nút Hủy được focus trước.<br>- **Tab 1 — Nội dung Bản dịch (Full Transcript)** *(Done)*: Xem lại theo từng câu, tìm kiếm, đổi ngôn ngữ, nút tải theo `exportFormats` của gói, nút **Xóa biên bản** (`FR-107`) và nút **Chia sẻ** (`EP08-S5`, `ShareTranscriptDialog`).<br>- **Tab 2 — Tóm tắt Nội dung AI (AI Meeting Summary)** *(Done)*: `AiSummaryPanel` với nút **"✨ Tóm tắt AI"** (`15 Cr` Pro / `25 Cr` Business+, xem lại `0 Cr`, gợi ý nâng cấp với `FREE`); hiển thị Overview, Key Takeaways `[mm:ss]` nhảy thẳng về câu tương ứng trên Tab 1 (tự xóa tìm kiếm nếu bị che và cuộn vào giữa), Action Items, đổi ngôn ngữ và tải `.md`.<br>- **Tab 3 — Phân tích & Chi phí Phiên (Chỉ Host)** *(Done)*: `SessionAnalyticsPanel` + `analytics-charts.tsx` hiển thị 4 KPI cards (`Đỉnh người nghe`, `Trung bình`, `Thời lượng`, `Tổng Credit`), biểu đồ SVG số người nghe theo thời gian & phân bố ngôn ngữ (`BUSINESS+`, hiện CTA nâng cấp ở `BASIC`), nút xuất CSV (`BUSINESS+`) / PDF (`ENTERPRISE`) và bóc tách Credit (theo thời lượng phòng LIVE cho các phiên mới hoặc 4 hạng mục cho phiên cũ) + 3 ngăn ví + từng khoảng flush (`Session Analytics`, `FR-408`). |
| **SCR-06** | `/dashboard/billing` | Host | `DONE` *(Stripe Sandbox + Elements + VietQR)* | Gồm **4 Tab**: (1) **Gói dịch vụ** (so sánh 4 gói `FREE`/`PRO`/`BUSINESS`/`ENTERPRISE`, Nâng cấp qua checkout, Hạ gói lên lịch qua `POST /subscriptions/downgrade` kèm banner gói đã lên lịch và nút "Giữ gói hiện tại" (`DELETE /subscriptions/downgrade`), gói `PAST_DUE` hạ gói qua checkout, Hủy gia hạn), (2) **Mua thêm Credit** (`PACK_S`/`M`/`L` kèm `+Bonus%`, Promo Code, Auto Degrade TTS, Saved Cards qua Stripe Elements & Auto Top-up), (3) **Lịch sử Nạp tiền** (`payment_transactions` + tải PDF/VAT), (4) **Lịch sử Sử dụng Credit** (`credit_ledger` + Modal đối soát từng interval & xuất CSV). |
| **SCR-07** | `/s/[shareToken]` | Bất kỳ ai có link (không cần tài khoản) | `DONE` | **Trang Xem lại Biên bản qua Link Chia sẻ** (`FR-409`, chỉ đọc, `noindex`, `Referrer-Policy: no-referrer`):<br>- Header: tên phòng, thời gian, thời lượng, hạn dùng của link; banner quyền riêng tư.<br>- **Tab Biên bản**: xem theo từng câu, đổi ngôn ngữ, chế độ song ngữ, tìm kiếm; nút tải theo `exportFormats` khi link bật `allowDownload`.<br>- **Tab Tóm tắt AI** (chỉ hiện khi `includeSummary` và đã có tóm tắt): Overview, Key Takeaways `[mm:ss]` nhảy tới câu tương ứng, Action Items. Không có nút tạo tóm tắt.<br>- `exportStatus` chưa `READY`: vẫn hiển thị biên bản và báo "Đang hoàn tất biên bản"; link không hợp lệ → màn hình "Link không tồn tại hoặc đã hết hạn". |
| **SCR-ADM-01** | `/admin`, `/admin/login` | System Admin | `DONE` | **Admin Executive & Ops Dashboard + Admin Login (`ADM-01`)**: Trang đăng nhập riêng `/admin/login` (`POST /api/v1/auth/admin/login`, kiểm tra role `ADMIN`), `AdminGuard` (`role === 'ADMIN'`) + `AdminShell` (kèm Đăng xuất) + `AdminConfirmReasonModal` dùng chung; KPI Doanh thu (Stripe/VietQR/Refund), COGS (STT/MT/TTS/Fan-out/Bedrock), Gross Margin % (cảnh báo `< 55%`), Credit (cấp/tiêu thụ/Breakage), phòng `ACTIVE`, người nghe online & DAU/MAU kèm bộ lọc `24h`/`7d`/`30d`/tùy chỉnh. |
| **SCR-ADM-02** | `/admin/hosts`, `/admin/hosts/[id]` | System Admin | `DONE` | **Quản lý Host & Anti-Abuse (`ADM-02`)**: Danh sách lọc/tìm Host, Hồ sơ 360°, nút Khóa/Mở khóa, Gán gói tay B2B, Cộng/Trừ Credit theo ngăn (bắt buộc Confirm + lý do), Retry S3 Export / Thu hồi Share Link, quản lý blocklist email rác, IP rate-limit & gỡ cooldown tài khoản đã xóa. |
| **SCR-ADM-03** | `/admin/plans-pricing` | System Admin | `DONE` | **Quản trị Gói, Entitlements & Bảng giá Động (`ADM-03`)**: Chỉnh 4 gói cố định + JSON `entitlements`, chỉnh 3 Top-up Packs, bảng đơn giá Credit động & tỷ giá `USD -> VND` kèm lịch sử phiên bản giá. |
| **SCR-ADM-04** | `/admin/payments` | System Admin | `DONE` | **Đối soát Giao dịch & Hoàn tiền (`ADM-04`)**: Tra cứu `payment_transactions` toàn sàn, nút **Export CSV** kế toán/VAT, Modal **Khớp tay VietQR** (nhập mã sao kê ngân hàng) và Modal **Hoàn tiền Stripe/VietQR**. Mỗi giao dịch có nhãn đỏ theo `reviewFlags` (chuyển trễ, sai số tiền, chuyển dư, chuyển trùng mã, Host đã xoá, chưa hủy được Stripe) để Admin biết khoản tiền nào cần xử lý tay. |
| **SCR-ADM-05** | `/admin/promos` | System Admin | `DONE` | **Quản lý Mã Khuyến mãi (`ADM-05`)**: Tạo/sửa/bật-tắt mã Promo & bảng thống kê lượt đổi, tổng Credit đã tặng vs tỷ lệ thực dùng. Form chọn loại mã `CREDIT_GRANT` / `STRIPE_DISCOUNT` (hiện các trường giảm giá Stripe); khi sửa mã `STRIPE_DISCOUNT` chỉ đổi được trạng thái bật/tắt. |
| **SCR-ADM-06** | `/admin/operations` | System Admin | `DONE` | **Vận hành Live, AI Kill-switch & Audit Logs (`ADM-06`)**: Danh sách phòng `ACTIVE` + nút **Force End Room**, trạng thái `5xx` & công tắc Kill-switch `Text-only` cho AWS/Azure Speech (`vi-VN`), cấu hình **System Banner**, thẻ **Worker Health**, và bảng tra cứu/Export CSV `admin_audit_logs` bất biến. |
