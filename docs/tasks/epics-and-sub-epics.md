# Phân rã Epic & Sub-Epic Theo Tính năng Chính (Feature Epics & Sub-Epics Breakdown)

- **Mã tài liệu**: `DOC-06-EPICS`
- **Phiên bản**: `1.6` (Đồng bộ các bản sửa code review realtime `R6..R12`: prune listener, phục hồi TTS sau hạ cấp, AppSync client, giới hạn `/subscribe`, chốt câu cuối khi `PAUSE`/`END_ROOM`, khoá dòng `rooms` — 9 Epics / 43 Sub-Epics)
- **Ngày cập nhật**: `2026-12-13`
- **Đồng bộ theo commit mới nhất**: `f7f0939` (`feat(web): move admin navigation into a full-height left sidebar (#170)`)
- **Tài liệu liên quan**:
  - [01-business-requirements-and-billing.md](../specs/01-business-requirements-and-billing.md)
  - [02-functional-specifications.md](../specs/02-functional-specifications.md)
  - [03-system-architecture-and-techstack.md](../specs/03-system-architecture-and-techstack.md)
  - [04-api-websocket-and-ui-specs.md](../specs/04-api-websocket-and-ui-specs.md)
  - [implementation-tasks-roadmap.md](../tasks/implementation-tasks-roadmap.md)

---

## 1. Tổng quan Ma trận Epic (9 Epics — 43 Sub-Epics)

Quy ước trạng thái & mức độ ưu tiên:
- **Trạng thái**: `DONE` (hoàn tất code + test + merge) | `IN_PROGRESS` (hoàn thiện một phần) | `TODO` (chưa triển khai).
- **Phân tầng phát hành (Release Priority)**:
  - **`P0 (MVP v1.0)`**: Bắt buộc để ra mắt bản thương mại đầu tiên có luồng End-to-End thu phí được.
  - **`P1 (Growth v1.1)`**: Tăng chuyển đổi & giữ chân khách (Social SSO, cả 2 cổng thanh toán, Auto Top-up, VAT PDF, AI Summary, Scheduled Room).
  - **`P2 (Enterprise v2.0)`**: Quy mô sự kiện lớn & vận hành chuẩn doanh nghiệp (White-label, 10 Speakers, Analytics PDF, Zero-Downtime 0ms Handover, Admin Portal đầy đủ).

| Mã Epic | Tên Epic (Feature chính) | Số Sub-Epic | Tham chiếu Specs | Trạng thái |
| :--- | :--- | :---: | :--- | :---: |
| **EPIC-01** | Nền tảng Hạ tầng, Cơ sở dữ liệu & CI/CD | 4 | `DOC-03-SAD`, `DOC-04-API-UI` | `IN_PROGRESS` (3/4 Done) |
| **EPIC-02** | Xác thực, Tài khoản, Hồ sơ & Quyền riêng tư Host | 5 | `MOD-01` (`FR-101`..`FR-105`, `FR-107`), `SCR-01` | `IN_PROGRESS` (4/5 Done) |
| **EPIC-03** | Gói Dịch vụ, Ví Credit 3 Ngăn, Thanh toán & Lịch sử | 6 | `MOD-05` (`FR-501`..`FR-503`, `FR-508`..`FR-509`), `SCR-02`, `SCR-06` | `DONE` (6/6 Done) |
| **EPIC-04** | Vòng đời Phòng & Tính năng Theo Gói | 5 | `MOD-02` (`FR-201`..`FR-208`), `FR-106`, `SCR-02` | `IN_PROGRESS` (3/4 Done; `EP04-S2..S4` Done; `EP04-S1` đã hủy) |
| **EPIC-05** | Thu âm Client & Tầng Ingest WebSocket Nhị phân | 3 | `MOD-03` (`FR-301`..`FR-302`), `SCR-03` | `DONE` (3/3 Done) |
| **EPIC-06** | Pipeline AI Dịch thuật Realtime & Trải nghiệm Người nghe | 5 | `MOD-03` (`FR-303`..`FR-306`), `MOD-04` (`FR-401`..`FR-405`), `SCR-03`, `SCR-04` | `DONE` (5/5 Done) |
| **EPIC-07** | Động cơ Tính cước Theo Từng Giây & Kiểm soát Cạn Credit | 3 | `MOD-05` (`FR-504`..`FR-507`) | `DONE` (3/3 Done) |
| **EPIC-08** | Biên bản Dịch thuật, AI Tóm tắt, Chia sẻ & Session Analytics | 5 | `MOD-04` (`FR-402`, `FR-406`..`FR-409`), `SCR-05`, `SCR-07` | `DONE` (5/5 Done) |
| **EPIC-09** | Độ sẵn sàng cao, Failover 0ms, Giám sát & Cổng Quản trị Admin (`ADM-01..06`) | 7 | `MOD-06` (`FR-601`..`FR-609`), `SCR-ADM-01..06` | `DONE` (7/7 Done) |

---

## 2. Sơ đồ Phụ thuộc Giữa các Epic (Execution Dependency Graph)

```mermaid
flowchart TD
    E1["EPIC-01: Platform Foundation, DB & IaC"]
    E2["EPIC-02: Auth, Identity, Profile & Privacy"]
    E3["EPIC-03: Plans, 3-Bucket Credit Wallet & Payments"]
    E4["EPIC-04: Room Lifecycle & Tier Features"]
    E5["EPIC-05: Client Audio & Binary WS Ingest"]
    E6["EPIC-06: Realtime AI Pipeline & Listener UX"]
    E7["EPIC-07: Per-Second Credit Billing & Quota Control"]
    E8["EPIC-08: S3 Transcripts, Bedrock Summary & Analytics"]
    E9["EPIC-09: HA Failover 0ms, Observability & Admin"]

    E1 --> E2
    E2 --> E3
    E2 --> E4
    E3 --> E4
    E4 --> E5
    E5 --> E6
    E3 --> E7
    E6 --> E7
    E6 --> E8
    E7 --> E8
    E6 --> E9
    E7 --> E9
```

---

## 3. Chi tiết Từng Epic & Sub-Epic

---

### EPIC-01: Nền tảng Hạ tầng, Cơ sở dữ liệu & CI/CD (Platform Foundation, DB & IaC)

- **Mục tiêu**: Xây dựng bộ khung Monorepo (`apps/web`, `apps/backend`), Clean Architecture trên FastAPI, lược đồ PostgreSQL 16 (18 bảng + Alembic `0001`..`0020`), Terraform đa môi trường và CI/CD tự động.
- **Trạng thái tổng thể**: `IN_PROGRESS` (Core BE/FE/DB/CI/CD dev đã xong; còn tạo Amplify `prod` & cấu hình protection rules).

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP01-S1** | Backend Core & Clean Architecture | `P0` | FastAPI factory (`app/main.py`), Pydantic Settings (`core/config.py`), RFC 7807 exception handlers (`core/exceptions/`), Security/JWT helpers (`core/security.py`), `integrations/s3.py` (`AwsS3Client` + `MockS3Client`), `GET /api/v1/health`. | Nền tảng BE | `DONE` |
| **EP01-S2** | PostgreSQL 16 Schema & Repositories | `P0` | 18 ORM models (`users`, `user_profiles`, `deleted_account_records`, `plans`, `subscriptions`, `credit_packs`, `credit_ledger`, `wallets`, `wallet_promo_grants`, `payment_transactions`, `promo_codes`, `promo_redemptions`, `rooms`, `room_transcripts`, `transcript_share_links`, `usage_ledger`, `pricing_configs`, `admin_audit_logs`), Alembic migrations `0001`..`0020`, Async Repository layer (`UserRepository`, `PlanRepository`, `WalletRepository`, `RoomRepository`, `ShareLinkRepository`, `Admin*Repository`). | `TASK-DB-01..03` | `DONE` |
| **EP01-S3** | Frontend Next.js 15 Foundation & Public Pages | `P0` | Next.js 15 App Router (`output: "standalone"`), TailwindCSS, API Client (`lib/api-client.ts`, `lib/api-base.ts`), Vitest + Testing Library setup, cụm trang công khai Landing/Pricing/Products/Legal/Help (`/`, `/pricing`, `/products/*`, `/privacy`, `/terms`, `/help`) & `SiteFooter`. Landing `/` thiết kế lại theo tình huống sử dụng (2026-12): `components/marketing/*`, từ điển `lib/i18n/messages/home.ts`, demo mô phỏng, FAQ JSON-LD (`FAQPage`) + ảnh Open Graph (`app/opengraph-image.tsx`), footer viết lại không dùng thuật ngữ kỹ thuật. | Nền tảng FE | `DONE` |
| **EP01-S4** | Terraform IaC & GitHub Actions CI/CD | `P0` | Terraform modules (`vpc`, `alb`, `ecs`, `ecr`, `rds`, `elasticache`, `cognito`, `appsync`, `s3_cloudfront` [đã bật CORS PUT], `iam`, `security`, `waf`, `dns_acm`, `amplify`, `ses`, `dev_box_ec2`) cho `local`/`dev`/`prod` (ECS `web` đã gỡ, FE chuyển sang AWS Amplify; Route 53 + ACM cho ALB/CloudFront); CI workflows (`backend-ci`, `frontend-ci`, `infra-ci`, `pr-check`). CD label-gated `deploy.yml` (matrix dev -> prod; OIDC: ECR `voicebridgeai/<env>/backend` IMMUTABLE + Alembic one-off task + ECS backend rollout có kiểm tra rollback, Amplify frontend; prod chờ dev; `workflow_dispatch` chỉ deploy commit trên `main` đã qua CI). Dev đã deploy thực tế (backend ECS qua CD; `dev.<root>`; FE là static export trên Amplify app không nối Git, CI tìm app theo tên rồi upload zip, nên Terraform tạo lại app không cần GitHub token). **Còn lại**: tạo Amplify prod (`make deploy-prod`, không cần token), bật Required reviewers cho Environment `prod` và required status checks cho `main`. | Hạ tầng & CI/CD | `IN_PROGRESS` |

---

### EPIC-02: Xác thực, Tài khoản, Hồ sơ & Quyền riêng tư Host (Authentication, Identity, Profile & Privacy)

- **Mục tiêu**: Hoàn thiện vòng đời tài khoản Host tích hợp Amazon Cognito (đăng ký + Anti-Abuse, OTP, đăng nhập, silent refresh bằng HttpOnly cookie, logout, quên/đặt lại mật khẩu, Social SSO), quản lý hồ sơ cá nhân/VAT và tuân thủ GDPR/PDPA.
- **Tham chiếu**: `MOD-01` (`FR-101`..`FR-105`, `FR-107`), `SCR-01`, `SCR-02.1`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP02-S1** | Đăng ký Host, Xác thực OTP & Welcome Bonus | `P0` | `POST /auth/register` (`409 Conflict` khi trùng email active, confirm password & ASCII password validation, Anti-abuse block disposable email & IP rate-limit), `POST /auth/confirm` (ACID khởi tạo `users`, `user_profiles`, `subscriptions` gói `FREE`, `wallets` 3 ngăn tặng `200 Cr` Promo), `POST /auth/resend-otp`, UI `/register` & `/verify-otp`. | `TASK-AUTH-01..03`, `TASK-UI-01` | `DONE` |
| **EP02-S2** | Đăng nhập, Silent Refresh & Logout/Revoke | `P0` | `POST /auth/login` (HttpOnly cookie `ws_refresh_token` & `ws_remember_me`), `POST /auth/refresh` (cookie-only), `POST /auth/logout` (`204`, `RevokeToken`/`GlobalSignOut` + Redis Blocklist), Cognito JWKS RS256, UI `/login` & Account Menu trên `DashboardHeader`. | `TASK-AUTH-04, 07, 08`, `TASK-UI-02` | `DONE` |
| **EP02-S3** | Quên mật khẩu & Đặt lại mật khẩu (OTP) | `P0` | `POST /auth/forgot-password` (anti-enumeration, 3 lần/15p), `POST /auth/reset-password` (5 lần sai OTP, `GlobalSignOut`), UI `/forgot-password` & `/reset-password`. | `TASK-AUTH-09..10`, `TASK-UI-03` | `DONE` |
| **EP02-S4** | Đăng nhập Social SSO (Google & Apple) | `P1` | Cognito Hosted UI / OAuth2 callback cho Google & Apple SSO, xử lý `privaterelay.appleid.com`, khởi tạo `FREE` + `200 Cr` Welcome Bonus cho user SSO mới, nối `SocialSsoButtons` *(UI nút đã có)*. | `TASK-AUTH-05..06` | `TODO` |
| **EP02-S5** | Hồ sơ Cá nhân, VAT, Avatar S3, Đổi mật khẩu & Xóa tài khoản (`FR-107`) | `P0` *(Profile)* / `P1` *(VAT/GDPR)* | `GET /users/me` (kèm `subscription`, `entitlements` & 3 ngăn Credit), `PATCH /users/me/{profile,preferences}`, `PUT /users/me/billing-info`, `POST /users/me/avatar/{upload-url,confirm}`, `POST /users/me/change-password`, `DELETE /users/me` (GDPR: huỷ Stripe subscription trước (fail-closed) + `subscriptions.status = CANCELLED` + xóa Cognito + thu hồi phiên Redis + ẩn danh PII giữ sổ cái + cooldown đăng ký lại 7 ngày & không cấp quyền lợi tài khoản mới qua `deleted_account_records`); UI `/dashboard/profile` (kèm Danger Zone) & `/dashboard/settings`. | `TASK-AUTH-11`, `TASK-PROF-01..06`, `TASK-UI-04` | `DONE` |

---

### EPIC-03: Gói Dịch vụ, Ví Credit 3 Ngăn, Thanh toán & Lịch sử (Plans, Subscriptions, Credit Wallet & Payments)

- **Mục tiêu**: Triển khai 4 gói Subscription cố định (`FREE`/`PRO`/`BUSINESS`/`ENTERPRISE`), `EntitlementGuard` cache Redis, ví Credit 3 ngăn (`Promo -> Plan -> Top-up`, `1 USD = 100 Credits`), 3 gói Top-up lẻ cố định (`PACK_S/M/L`), Grace Period 3 ngày, SES Notification Matrix, Auto Top-up, Promo Code và 2 sổ Lịch sử Nạp tiền + Lịch sử Sử dụng.
- **Tham chiếu**: `MOD-05` (`FR-501`..`FR-503`, `FR-508`, `FR-509`), `SCR-02`, `SCR-06`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP03-S0** | Schema 4 Gói, Subscription, Credit Packs, `EntitlementGuard` & Cron Sweep | `P0` | Migration `0005_credit_plans_and_ledger` (`plans`, `subscriptions`, `credit_packs`, `credit_ledger`, ví 3 ngăn); seed 4 gói (`$0`/`$19`/`$59`/`$199`) + 3 packs (`$10`/`$30`/`$100`); `EntitlementGuard` cache Redis; APIs `GET /plans`, `GET /credit-packs`, `GET/POST /subscriptions/*`; Cron sweep hết hạn + Grace Period 3 ngày + SES Notification Worker (8 sự kiện) + Anti-abuse blocklist cho `FREE`. | `TASK-PLAN-01..04` (`FR-501`, `FR-509`) | `DONE` |
| **EP03-S1** | Ví Credit 3 Ngăn & Cài đặt Tiết kiệm | `P0` | REST API `GET /api/v1/wallets/me` (3 ngăn Credit + hạn dùng + đồng bộ Redis live), `PATCH /api/v1/wallets/me/settings` (`autoDegradeTts`, `PRO+`), nối dữ liệu thật cho `WalletCard` & `/dashboard/billing`. | `TASK-WAL-01..02` | `DONE` |
| **EP03-S2** | Thanh toán Quốc tế qua Stripe (Subscription + Top-up Pack) | `P1` *(hoặc `P0` nếu mở thị trường Global trước)* | `POST /subscriptions/checkout` & `POST /wallets/topup` (`PACK_S/M/L` + `% Bonus` theo gói) dùng `httpx.AsyncClient` + `MockStripeClient` offline; Webhook `POST /webhooks/payment/stripe` verify HMAC-SHA256 `Stripe-Signature` & xử lý idempotent `FOR UPDATE` (`checkout.session.completed`, `invoice.paid` [bỏ qua hoá đơn đến muộn có `invoice_period[0] <= current_period_start`], `invoice.payment_failed` -> `PAST_DUE` [bỏ qua hoá đơn đã trả hoặc thuộc kỳ cũ], kỳ subscription lấy theo Stripe, `customer.subscription.deleted`); hạ gói trả phí qua `POST /subscriptions/downgrade` (đổi Price Stripe không proration, áp dụng từ hoá đơn gia hạn đầu tiên tính Price mới; hủy lịch bằng `DELETE`). | `TASK-PAY-01..02` | `DONE` |
| **EP03-S3** | Thanh toán Nội địa qua VietQR Động & Webhook IPN | `P0` *(thị trường VN)* | Sinh mã VietQR EMVCo / NAPAS 247 (`integrations/vietqr.py` + `segno` PNG Base64, tỷ giá `pricing_configs.usd_to_vnd_rate`) cho gói Subscription 30 ngày (gia hạn sớm cùng gói chỉ nối `current_period_end + 30d`, `plan_credits` kỳ mới do `CreditSweepWorker` cấp khi kỳ cũ hết hạn, không rollover; tự huỷ Stripe cũ khi chuyển cổng, lỗi thì `pendingStripeCancel` + sweep thử lại; webhook và đối soát ADM-04 dùng chung `services/vietqr_subscription.py`) & Top-up Pack, TTL 15p (`CreditSweepWorker` sweep `EXPIRED`), `GET /wallets/transactions/{id}` polling 3s, Webhook SePay `POST /webhooks/payment/vietqr` verify `Apikey`/HMAC + regex `TR\d{6}` + chỉ đổi giao dịch `PENDING`/`EXPIRED` (đã `SUCCEEDED`/`REFUNDED` -> retry là no-op, khoản chuyển khác ghi `duplicatePayments`) + nhận khi thiếu `< 1000 VND` hoặc chuyển dư (`overpaidVnd`) + ân hạn 30p cho khoản chuyển trễ, Admin thấy `reviewFlags`; ngoài local bắt buộc cấu hình đủ ngân hàng + key webhook mới sinh QR -> kích hoạt gói / cộng `topup_credits` + email `PAYMENT_SUCCEEDED` + nhắc gia hạn T-7/T-3/T-1, wiring Secrets Manager Terraform + `VietQrPaymentModal` trên `PlansTab`, `CreditPackGrid`, `QuickTopupModal` (trạng thái hết hạn do server quyết định, poll tiếp sau `EXPIRED`; trang Billing tải lại ví khi Host quay lại tab). | `TASK-PAY-03..04` | `DONE` |
| **EP03-S4** | Thẻ đã lưu (PCI-DSS) & Tự động Nạp gói Credit (`Auto Top-up`) | `P1` | APIs Stripe SetupIntent (`POST setup-intent`, `POST confirm`, `GET`, `DELETE` tự tắt `autoTopupEnabled` khi xóa thẻ mặc định — `BUSINESS+`), `PUT /wallets/auto-topup`, `AutoTopupWorker` Stripe Off-session Charge kèm Redis lock `lock:auto_topup:{hostId}` (5p), ghi `PENDING` trước khi charge (idempotency key = `transaction_id`, replay khi timeout) và webhook `payment_intent.succeeded/payment_failed` để đối soát. | `TASK-WAL-03..04`, `TASK-PAY-05` | `DONE` |
| **EP03-S5** | Lịch sử Nạp tiền, Lịch sử Sử dụng, Promo Code & UI 4 Tab (`SCR-06`) | `P0` *(Lịch sử + Promo)* / `P1` *(PDF VAT)* | APIs `GET /wallets/me/topup-history`, `GET /wallets/me/usage-history` (`credit_ledger`), `GET /wallets/me/sessions/{roomId}/breakdown` (JSON + CSV UTF-8 BOM), `GET /wallets/transactions/{txId}/receipt` (PDF / VAT `fpdf2`), `POST /wallets/promo-redeem`; trang `/dashboard/billing` đủ 4 tab. | `TASK-WAL-05..07`, `TASK-PAY-06`, `TASK-UI-11` | `DONE` |

---

### EPIC-04: Vòng đời Phòng & Tính năng Theo Gói (Room Lifecycle & Tier Features)

- **Mục tiêu**: Toàn bộ vòng đời phòng dịch (`1-on-1` & `Broadcast`), Mic Check Lobby, kiểm tra `EntitlementGuard` + `maxConcurrentRooms`, cấp Ephemeral JWT cho Guest Listener và các tính năng nhỏ mở rộng theo gói.
- **Tham chiếu**: `MOD-02` (`FR-201`..`FR-208`), `FR-106`, `SCR-02`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP04-S1** | ~~CRUD Bộ Từ điển Chuyên ngành & Đồng bộ AWS~~ | — | **Đã hủy (2026-12-07)**: Amazon Transcribe chỉ cho `100` custom vocabulary mỗi tài khoản và đã bỏ `SoundsLike`/`IPA`, nên chi phí vận hành vượt giá trị. Đã gỡ trang marketing, dòng bảng giá, quyền lợi gói (`maxCustomVocabs`/`maxTermsPerVocab`), ORM model, bảng `custom_vocabularies` và cột `rooms.vocabulary_id` (migration `0014`). | `TASK-VOC-01..08` (hủy) | `CANCELLED` |
| **EP04-S2** | Tạo Phòng, Entitlement/Balance Check, Mic Check Lobby & QR | `P0` | `EntitlementGuard` + balance check `>= 10 phút` (`402`), REST APIs `POST/GET /rooms`, `GET /rooms/{id}`, `GET /rooms/{id}/qr` (SVG/PNG via `segno`), Mic Check Lobby (`IDLE` `0 Cr`), nối API thật cho `/dashboard` (`CreateRoomCard`, `RecentRoomsList`) & `RoomShareQrModal`. | `TASK-ROOM-01..04, 12`, `TASK-UI-05..06, 08` | `DONE` |
| **EP04-S3** | Guest Listener Join, Ephemeral Auth & Presence | `P0` | Public API `GET /rooms/check/{roomCode}`, `POST /rooms/join` (verify bcrypt passcode, kiểm tra `maxListeners` theo gói, ký Ephemeral JWT 4h chỉ Subscribe AppSync), `POST /rooms/{id}/heartbeat` (TTL `90s` [`LISTENER_PRESENCE_TTL_SECONDS = 90`] tự dọn sĩ số & `tts_count`), UI `/r/[roomCode]` kèm AI Consent Banner (`FR-107`) và gửi heartbeat ngay khi `visibilitychange === "visible"`. | `TASK-ROOM-05..06, 13` | `DONE` |
| **EP04-S4** | Cấu hình phòng trước START (khóa sau START) & State Machine | `P0` | APIs `PATCH /rooms/{id}/languages` (check `maxTargetLangs`) và `PATCH /rooms/{id}/permissions` **chỉ ở `IDLE`, trả `409` sau `START`**, `POST /rooms/{id}/state` (`START`/`PAUSE`/`RESUME`/`END_ROOM`, giới hạn 15 phút cho gói `FREE`, định tuyến song công `1-on-1` burn rate x2; chuyển trạng thái và sửa cấu hình khoá dòng `rooms` bằng `SELECT … FOR NO KEY UPDATE`, `segmentStartedAt` được đọc-và-xoá nguyên tử bằng Lua nên `END_ROOM`/`PAUSE` đồng thời không cộng `total_duration_sec` hai lần; `PAUSE`/`END_ROOM` qua REST để phiên ingest chốt câu đang nói (chờ `Final` tối đa 4s) trước khi đóng), UI Host Control `/dashboard/rooms/[roomId]` (cấu hình chỉ xem sau START + khung phụ đề song ngữ `LiveTranscriptFeed`). | `TASK-ROOM-07..11` | `DONE` |
| **EP04-S5** | Tính năng Mở rộng Theo Gói (`Scheduled`, `Multi-Speaker`, `Branding`, `Voice`, `Profanity`) | `P1` *(Scheduled, Profanity, Voice)* / `P2` *(Multi-Speaker, White-label)* | Lên lịch phòng trước (`PRO+`), lọc từ nhạy cảm (`PRO+`), chọn giọng TTS Nam/Nữ (`BUSINESS+`), phân quyền nhiều Diễn giả (`BUSINESS` 3 / `ENTERPRISE` 10), Custom Logo/Màu & White-label phòng nghe (`BUSINESS+`). | `TASK-ROOM-14..15` (`FR-207`, `FR-208`) | `TODO` |

---

### EPIC-05: Thu âm Client & Tầng Ingest WebSocket Nhị phân (Client Audio Capture & Binary WebSocket Ingest)

- **Mục tiêu**: Xây dựng đường truyền âm thanh độ trễ thấp từ trình duyệt Speaker lên FastAPI Backend theo giao thức nhị phân 16-byte (`>IQBBH`), tích hợp VAD cắt khoảng lặng, bộ đệm vòng tròn 2 phía (5s Client / 10s Redis) và ACK 500ms.
- **Tham chiếu**: `MOD-03` (`FR-301`..`FR-302`).

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP05-S1** | Giao thức Khung Âm thanh Nhị phân 16-byte (`>IQBBH`) | `P0` | Hoàn thiện bộ đóng gói/giải mã khớp từng byte giữa Python (`app/schemas/ws_protocol.py`) và TypeScript `DataView` (`apps/web/src/lib/audio-protocol.ts`), kèm unit test cross-protocol golden vector. | `TASK-AUD-03` | `DONE` |
| **EP05-S2** | Browser AudioWorklet, VAD & Local Ring Buffer 5s | `P0` | Module `AudioWorkletProcessor` (`public/worklets/pcm-capture-processor.js`) downsample PCM 16kHz 16-bit Mono `100ms/frame` (kèm low-pass anti-alias biquad + nội suy liên tục qua biên chunk), Energy RMS + hangover VAD gắn cờ `is_speech`, Client Local Ring Buffer 50 frames (5s) tự cắt tỉa theo `lastCommittedSeq`, `AudioIngestClient` reconnect replay (client mới giữ frame tới khi nhận handshake `STREAM_ACK` rồi đánh số tiếp từ `lastReceivedSeq + 1`) & `HostMicPanel` trên `SCR-03`. | `TASK-AUD-01..02, 04` | `DONE` |
| **EP05-S3** | FastAPI WebSocket Ingest, Redis Stream 10s & ACK Loop | `P0` | Endpoint `WS /ws/v1/rooms/{roomId}/ingest` (`app/ws/v1/ingest.py` + `app/ws/handshake.py` + `app/ws/audio_ingest.py`), xác thực Host/Speaker fail-closed, ghi đệm Redis Stream `room:{id}:audio_buffer` (`MAXLEN ~ 100`, binary Redis), replay phần tiếng nói chưa chốt `Final` (`last_committed_seq < seq ≤ last_received_seq`) từ stream ở nền trên phiên Transcribe riêng nhịp `1×` khi Host kết nối lại (`app/ws/ingest_replay.py`), vòng lặp `STREAM_ACK` mỗi 500ms và cơ chế tự động `PAUSED` khi im lặng liên tục 15 phút (`ROOM_AUTO_PAUSED`). | `TASK-AUD-05..08` | `DONE` |

---

### EPIC-06: Pipeline AI Dịch thuật Realtime & Trải nghiệm Người nghe (Realtime AI Translation Pipeline & Listener Experience)

- **Mục tiêu**: Vận hành chuỗi AI bất đồng bộ `Transcribe Streaming -> Translate (Song song N ngôn ngữ) -> Multi-Provider Neural TTS (Polly + Fallback vi-VN) -> AppSync Events Fan-out` đạt SLA (`Partial < 500ms`, `Final < 800ms`, `TTS < 1.2s`) cùng `SCR-03` & `SCR-04`.
- **Tham chiếu**: `MOD-03` (`FR-303`..`FR-306`), `MOD-04` (`FR-401`..`FR-405`), `SCR-03`, `SCR-04`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP06-S1** | Streaming STT qua Amazon Transcribe (HTTP/2) | `P0` | Integration `integrations/transcribe.py` (native `asyncio` + offline mock), bơm frame `vad_flag=1`, *(gắn `VocabularyFilterMethod` cho Profanity Filter: Planned cùng `EP04-S5`)*, tách `Partial` (`< 350ms`) vs `Final` kèm `seqStart`/`seqEnd`/`startTimeMs`/`endTimeMs`, đẩy `SOURCE_TRANSCRIPT` realtime lên ô Source (`SCR-03`) hỗ trợ cả **Micro** (`getUserMedia`) và **Tab trình duyệt** (`getDisplayMedia`). | `TASK-AI-01..02` | `DONE` |
| **EP06-S2** | Parallel N-Language MT & Partial Debounce | `P0` | Integration `integrations/translate.py` (`aioboto3` + offline mock), Debounce `Partial` (`>= 1s` **và** $\ge 3$ từ mới, ngân sách ký tự `3x` độ dài câu; chỉ tính Credit ký tự `Final`, ký tự dịch tạm ghi vào giá vốn), `asyncio.gather` dịch song song tối đa 10 ngôn ngữ `< 150ms`, gắn Custom Terminology nếu có, đẩy `SUBTITLE_SEGMENT` trực tiếp lên ô Target (`SCR-03`). | `TASK-AI-03..04` | `DONE` |
| **EP06-S3** | Smart Demand-Driven Multi-Provider TTS (`Polly` + `Azure Speech vi-VN`) | `P0` | `TTSProviderAdapter` (`integrations/tts.py`): kiểm tra `entitlements.allowTts` & `HGET room:{id}:tts_count {lang} > 0`; gọi Amazon Polly Neural (primary, voice theo ngôn ngữ) và **Azure AI Speech Neural (`southeastasia`, REST via `httpx.AsyncClient`)** cho `vi-VN` (`HoaiMyNeural`), `th-TH`, `id-ID` (tự hạ `Text-only` + `0 Cr` khi lỗi; client S3/Translate/Polly/Azure tạo một lần trong lifespan và dùng lại connection pool với timeout rõ ràng); tổng hợp và upload `.mp3` lên S3 (24h, prefix `tts/`) song song từng ngôn ngữ qua `RealtimeTtsPipeline` (`services/tts_pipeline.py`), trả `ttsAudioUrl` CDN thật trong `SUBTITLE_SEGMENT`. Bật/tắt TTS của Listener không cần endpoint riêng — đã gộp vào `POST /rooms/{id}/heartbeat` có sẵn từ `EP04-S3`. Billing tick mỗi 1s prune Listener quá `90s` (`LISTENER_PRESENCE_TTL_SECONDS = 90`) không heartbeat và tính lại `tts_count`, nên khi mọi Listener rời phòng thì TTS dừng và không còn tính phí. | `TASK-AI-05..06, 10` | `DONE` |
| **EP06-S4** | Commit Segment, Live Buffer & AppSync Fan-out | `P0` | Cập nhật `last_committed_seq` đơn điệu nguyên tử cùng ghi log bền `TranscriptLog` (`ZSET room:{id}:transcript_log`, ghi kép List legacy trong giai đoạn chuyển tiếp) bằng một Redis Lua script `_LUA_COMMIT_FINAL` + trim Redis audio buffer; REST `GET /api/v1/rooms/{id}/transcripts` phân trang `getAllRoomTranscriptsAfter` (`limit=500`) đồng bộ F5/vào muộn; `RoomSubtitleHub` (`WS /ws/v1/rooms/{id}/subscribe?afterSeq=` lấy bù server tối đa `500` câu + `CATCHUP_TRUNCATED`, `RESYNC` cục bộ khi `SubtitleRelay` reconnect + đóng `4409` phòng đã kết thúc, đóng `1013` khi hàng đợi đầy toàn `Final`, `SWITCH_LANG`; Listener phải còn presence active, tối đa `2` kết nối mỗi `listener_id`) & publish `SUBTITLE_SEGMENT` qua `AppSyncClient` trong background task có giới hạn concurrency (tách khỏi critical path STT; `_shutdown()` drain ngắn tác vụ TTS/AppSync đang chạy trước khi release billing; `_forward_speech()` bỏ qua lỗi của stream STT đã rotate; `AppSyncFanoutSubtitlePublisher` trong `subtitle_bus.py` phát song song lên AWS AppSync Events (`/rooms/{roomId}/{channelSecret}/lang/{lang}` & `/control`, provisioned bằng `AWS::AppSync::Api` + `ChannelNamespace rooms` trong Terraform) khi `APPSYNC_ENDPOINT_URL`/`APPSYNC_REALTIME_URL`/`APPSYNC_API_KEY` được cấu hình (`dev`/`prod`); `POST /rooms/join` trả `realtime` config để `SCR-04` (`createListenerSubscriber` + `AppSyncEventsTransport`) nối trực tiếp AppSync Events kèm tự fallback về `/subscribe` ở `local`/`test` hoặc khi lỗi handshake ban đầu; Host `SCR-03` giữ `/subscribe` + Subtitle Bus Redis Pub/Sub. | `TASK-AI-07..09` | `DONE` |
| **EP06-S5** | Host Studio (`SCR-03`), Listener View (`SCR-04`) & Adaptive Audio Queue | `P0` | Trang `/dashboard/rooms/[roomId]` (Mic Check Lobby, Waveform 60fps, đèn VAD, đồng hồ Credit từng giây `BILLING_TICK`, phụ đề live, nút Start/Pause/End, auto-connect WS khi `START`); trang mobile-first `/r/[roomCode]` (Banner AI Consent `FR-107`, Floating Bar đổi ngôn ngữ `< 200ms`, nút Loa TTS, Đơn ngữ/Song ngữ, Smart Auto-scroll) + `AdaptiveAudioQueue` (`1.2x` khi hàng đợi dồn). | `TASK-AI-11`, `TASK-UI-07, 09` | `DONE` |

---

### EPIC-07: Động cơ Tính cước Theo Từng Giây & Kiểm soát Cạn Credit (Per-Second Credit Billing & Quota Control)

- **Mục tiêu**: Triển khai cơ chế tính cước công bằng theo từng giây sử dụng thực tế (không làm tròn block 10s), trừ nguyên tử theo thứ tự 3 ngăn `Promo -> Plan -> Top-up` hỗ trợ nhiều phòng chạy song song, loại trừ 100% lỗi AI `5xx`, cùng 3 ngưỡng bảo vệ Host.
- **Tham chiếu**: `MOD-05` (`FR-504`..`FR-507`), `DOC-01-BRD` Mục 5.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP07-S1** | Bộ đo đếm Lưu lượng Từng Giây (`1s Redis`) & Công thức Credit | `P0` | Vòng lặp 1 giây tính Credit theo thời lượng phòng `LIVE` và số ngôn ngữ đích (`5.00 Cr/phút + 2.00 Cr/phút/ngôn ngữ thêm`, PR `#161`, migration `0018_time_based_room_pricing`), kèm sub-cent carry-over và rolling burn rate; đồng thời đo `audio_seconds`, `listener_seconds`, `mt_chars` (Final + Partial), `tts_chars` làm AWS COGS (`usage_ledger.*_cost`), loại trừ 100% lỗi AI `5xx`. | `TASK-MET-01..02` | `DONE` |
| **EP07-S2** | Khấu trừ 3 Ngăn Nguyên tử (`15s` / Event ACID Flush) & `BILLING_TICK` | `P0` | Trừ realtime mỗi 1s trên Redis `wallet:{hostId}:credits` (Lua script, cùng lúc ghi journal usage; `WATCH/MULTI/EXEC` fallback chỉ còn cho các thao tác ví không ghi journal, an toàn khi nhiều phòng chạy song song qua `wallet:{hostId}:active_rooms`) + phát `BILLING_TICK`; flush ACID xuống PostgreSQL (`wallets` theo thứ tự `Promo -> Plan -> Top-up` + `usage_ledger`) mỗi 15s và ngay khi `PAUSE`/`END_ROOM`/`QUOTA_EXHAUSTED` (lỗi DB thoáng qua ở flush định kỳ 15s được retry tối đa 3 lần liên tiếp trước khi ngắt phiên, và mọi flush lỗi trước khi commit đều trả cửa sổ về bộ đếm để lần sau ghi lại; nếu chính flush cuối khi đóng phiên lỗi thì log `ERROR` số Credit chưa ghi và `release()` vẫn chạy best-effort `_release_redis_on_flush_error()` dọn `active_rooms` trước khi re-raise, đồng thời `ws/v1/ingest.py` gọi `release_redis_if_inactive()` sau khi nhả `ingest_owner_lock` để không rò rỉ slot phòng); tổng hợp 1 dòng `ROOM_USAGE` vào `credit_ledger` khi kết thúc phòng (unique theo phòng, REST `END_ROOM` và WS `release()` đọc `rooms.status` từ PostgreSQL và upsert sau khi khoá dòng `rooms`; `_prior_duration_seconds` khi mất `segmentStartedAt` dùng `max(total_duration_sec, elapsed_since_start)` không cộng đúp thời gian pause; `usage_ledger` unique `(room_id, interval_index)`, migration `0007`); mỗi tick ghi usage vào journal Redis `wallet:{hostId}:journal:<roomId>` cùng script Lua trừ ví, flush claim journal theo token lưu ở `usage_ledger.flush_token` (unique, migration `0009`) nên Task crash không làm mất tới `15s` usage chưa flush: phiên ingest kế tiếp, lần chuyển trạng thái phòng kế tiếp qua REST, hoặc bước 5 của `CreditSweepWorker` (phòng bị bỏ `ACTIVE`) khôi phục đúng 1 lần; Redis mất journal thì phiên đối chiếu `usage_ledger.journal_seqs` trước khi ghi lại các batch bị mất; delta Redis sync theo từng ngăn (không ghi đè khoản trừ chưa flush khi mua/gia hạn/huỷ gói hay sweep; `wallets.version` + `wallet:{hostId}:seed_floor` chống cộng trùng/mất delta khi phòng mới seed đúng lúc có thay đổi) & pre-flush trước `AutoTopupWorker` (mỗi phiên thử tối đa 1 lần/60s, kể cả khi lần thử lỗi hoặc thẻ bị từ chối; khi `AutoTopupWorker.auto_topup_disabled` là `True` — đã tắt trong PG hoặc vừa bị tắt sau charge lỗi — `RoomBillingSession` đặt `_auto_topup_enabled = False` và ngừng thử lại trong phần còn lại của phiên). | `TASK-MET-03..04` | `DONE` |
| **EP07-S3** | Cảnh báo Cạn Credit, Hạ cấp mềm TTS & Đóng phòng An toàn | `P0` | Xử lý 3 ngưỡng chính xác tới từng giây: `< 5 phút` (`LOW_BALANCE_WARNING` + Popup mua nhanh `PACK_S/M/L` mở Stripe tab mới không ngắt WS), `< 1 phút` (`GRACEFUL_DEGRADATION` set `ttsDegraded=1` trên `room:{id}:state`, xóa `tts_count`, broadcast Listener tắt TTS giữ phụ đề; chỉ thoát khi số dư `>= 2 phút` (hysteresis), khi đó dựng lại `tts_count` từ Listener đang active; trạng thái hạ cấp đọc lại từ Redis khi Host kết nối lại), `= 0 Cr` hoặc trần `15p` gói `FREE` (`QUOTA_EXHAUSTED` dừng nhận audio, chờ `Final` tối đa 4s, flush giây lẻ cuối, đóng phòng `ENDED` + `credit_ledger`, đóng WS `4402`). | `TASK-MET-05..07` | `DONE` |

---

### EPIC-08: Biên bản Dịch thuật, AI Tóm tắt & Session Analytics (Transcripts Export, Bedrock Summary & Analytics)

- **Mục tiêu**: Đồng bộ lịch sử khi F5/vào muộn, tự động đóng gói biên bản đa định dạng lên S3 theo retention từng gói (`7/30/90/365 ngày`; hạ gói vẫn tải được các định dạng theo snapshot `exportFormats` chụp lúc `END_ROOM` cho tới khi hết hạn), quyền xóa biên bản GDPR, link chia sẻ xem lại biên bản sau phiên cho người không có tài khoản, tạo tóm tắt AI đa ngôn ngữ qua Bedrock (`0 Cr` cache) và thống kê phân tích phiên.
- **Tham chiếu**: `MOD-04` (`FR-402`, `FR-406`..`FR-409`), `FR-107`, `SCR-05`, `SCR-07`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP08-S1** | Đồng bộ Lịch sử Phụ đề Trực tiếp & Sau phiên | `P0` | `GET /api/v1/rooms/{id}/transcripts?lang=&afterSeq=&limit=` đọc từ Redis `transcript_log` (khi ACTIVE, hoặc ENDED nhưng export chưa `READY`) hoặc S3 `master.json` (khi export `READY`), ghép nối mượt không trùng câu. | `TASK-TRN-01` | `DONE` |
| **EP08-S2** | S3 Transcript Compiler Worker, Export Pre-signed URL & Xóa GDPR | `P0` *(txt/srt)* / `P1` *(vtt/csv/GDPR)* | Outbox `room_transcripts.export_status` + `export_formats` snapshot ghi cùng transaction `END_ROOM`, `workers/transcript_export_worker.py` xuất `.json/.txt/.md/.srt/.vtt/.csv` lên S3, `GET /rooms/{id}/transcripts/export` (presigned URL 3600s, check `exportFormats` ∪ snapshot & `allowListenerDownload`), `DELETE /rooms/{id}/transcripts` (GDPR `204`), và bước 6 `CreditSweepWorker` quét hết hạn hằng giờ *(thu hồi link chia sẻ làm ở `EP08-S5`)*. | `TASK-TRN-02..06` | `DONE` |
| **EP08-S3** | On-Demand AI Meeting Summary (Amazon Bedrock) & Cache `0 Cr` | `P1` | Integration `integrations/bedrock.py` (Converse + forced tool use), `POST /rooms/{id}/summary` (đồng bộ, `aiSummaryLevel`: `PRO` `15 Cr` / `BUSINESS+` `25 Cr`, trả cache `0 Cr` nếu `READY`, trừ Credit 1 lần qua `credit_ledger` + `uq_credit_ledger_ai_summary`, migration `0012_ai_summary`), `GET /rooms/{id}/summary` (Host hoặc Listener khi bật `allowListenerDownload`). | `TASK-TRN-07..10` | `DONE` |
| **EP08-S4** | Màn hình Lịch sử Dịch, Tóm tắt AI & Session Analytics (`SCR-05`) | `P1` *(Transcript/Summary)* / `P2` *(Analytics PDF)* | Trang `/dashboard/rooms/[roomId]/history` 3 tab: Full Transcript (tìm kiếm, đổi ngôn ngữ, tải theo gói, xóa GDPR), AI Summary (`AiSummaryPanel`, tải `.md`, nhảy mốc `[mm:ss]`), và Session Analytics & Credit Breakdown (`GET /rooms/{id}/analytics?format=json\|csv\|pdf`, migration `0015_usage_ledger_analytics` lưu `peak_listeners` & `language_listener_seconds`, xuất CSV `BUSINESS+` / PDF `ENTERPRISE` via `fpdf2`). | `TASK-UI-10`, `FR-408` | `DONE` |
| **EP08-S5** | Link Chia sẻ Xem lại Biên bản sau Phiên (`SCR-07`) | `P1` | Bảng `transcript_share_links` (migration `0013_transcript_share_links`, token chỉ lưu SHA-256), APIs Host `POST/GET /rooms/{id}/share-links` + `DELETE /rooms/{id}/share-links/{linkId}`, APIs công khai `GET /shared/{token}` + `/transcripts` + `/summary` + `/export` (`404` đồng nhất, rate limit `60/phút/IP`), thu hồi toàn bộ link khi xoá/hết hạn biên bản (`TranscriptRetentionService.purge`), hộp thoại Chia sẻ trong `SCR-05` và trang công khai `/s/[shareToken]`. | `TASK-TRN-11`, `TASK-UI-14`, `FR-409` | `DONE` |

---

### EPIC-09: Độ sẵn sàng cao, Failover 0ms, Giám sát & Cổng Quản trị Admin (HA, Observability & System Admin Portal)

- **Mục tiêu**: Vận hành Production chuẩn doanh nghiệp: chuyển đổi container không rớt từ khi deploy hoặc crash, giám sát độ trễ P95/biên lợi nhuận trên CloudWatch và xây dựng trọn bộ **System Admin Portal** (1 vai trò `ADMIN` duy nhất tại `/admin/*`, 6 phân hệ `ADM-01..06` kèm `admin_audit_logs` bất biến).
- **Tham chiếu**: `MOD-06` (`FR-601`..`FR-609`), `SCR-ADM-01`..`SCR-ADM-06`.

| Mã Sub-Epic | Tên Sub-Epic | Ưu tiên | Scope & Deliverables chính | Tasks liên quan | Trạng thái |
| :--- | :--- | :---: | :--- | :--- | :---: |
| **EP09-S1** | Zero-Downtime `SIGTERM` Handover & Crash Replay Failover | `P2` | `DrainCoordinator` (`app/core/lifecycle.py`) hook `SIGTERM` -> `/api/v1/health` trả `503` (`draining`), từ chối `/ingest` & `/subscribe` mới với `1012`, đóng `/subscribe` cục bộ bằng `1012`; `/ingest` đợi `isFinal` (tối đa `8s`), flush STT/billing -> gửi `PREPARE_HANDOVER` (`resumeFromSeq`); FE `AudioIngestClient` Make-Before-Break giữ `retiringWs` tới khi `Conn B` nhận `STREAM_ACK` đầu tiên (fallback `5s`), kèm ACK watchdog `2s` (`ackTimeoutMs`) kích hoạt reconnect `0ms` + Redis Stream `UncommittedAudioReplay` & Client Ring Buffer 3p. *(ECS `UpdateTaskProtection` tách follow-up khi bật multi-task Auto Scaling).* | `TASK-OPS-01..02` | `DONE` |
| **EP09-S2** | Deep Health Check & CloudWatch Observability | `P1` *(Health)* / `P2` *(Alarms)* | `GET /api/v1/health` kiểm tra sâu PostgreSQL (`SELECT 1`) + Redis (`PING`) kèm `latenciesMs` (`503` khi `degraded`/`draining`); CloudWatch EMF (`app/core/metrics.py` + logger `app.metrics` + `MetricsReporterWorker` khóa Redis `lock:metrics:room_gauges`) phát `ActiveRoomsCount`, `TotalListenersCount`, `Stt/Mt/Tts/EndToEndLatencyMs`, `BillingDeductionErrorsCount`; Terraform module `observability` (Dashboard + SNS + Alarm `EndToEndLatencyMs P95 > 1500ms` trong 3 phút, `BillingDeductionErrorsCount >= 1`, ALB `UnHealthyHostCount >= 1`). | `TASK-OPS-03..04` | `DONE` |
| **EP09-S3** | Admin Foundation (`require_admin`, `admin_audit_logs`, `pricing_configs`) & Executive Dashboard (`ADM-01`) | `P1` | Migration `0016_admin_portal` (`pricing_configs` kèm seed v1 & unique active index, `admin_audit_logs` append-only với trigger PG + SQLAlchemy listener); dependency `require_admin` (`403 ADMIN_ACCESS_REQUIRED`) & `AdminAuditService.record` bắt buộc `reason` (`3..1000` ký tự); `GET /api/v1/admin/stats/overview` (Doanh thu Stripe/VietQR/Refund, Credit granted/consumed/expired, COGS gồm Bedrock summary, Gross Margin % cảnh báo `< 55%`, phòng live, người nghe online, DAU/MAU). | `TASK-OPS-08..09` (`FR-604`) | `DONE` |
| **EP09-S4** | Admin Quản lý Host 360°, Ví Thủ công, Anti-Abuse & Gói/Bảng Giá Động (`ADM-02`, `ADM-03`) | `P1` *(Host/Pricing)* / `P2` *(B2B)* | APIs `GET /admin/hosts/*`, `POST /admin/hosts/{id}/{status,subscription}`, `POST /admin/wallets/{id}/adjust` (3 ngăn), `GET/PUT /admin/anti-abuse/domains`, `GET/DELETE /admin/anti-abuse/rate-limits`, `GET/DELETE /admin/anti-abuse/deleted-cooldowns`, `POST /admin/rooms/{id}/retry-export`, `DELETE /admin/share-links/{linkId}`, `GET/PUT /admin/{plans,credit-packs,pricing}` (kèm tỷ giá VND + invalidate Redis cache). Xem kế hoạch chi tiết tại [admin-portal-plan.md](admin-portal-plan.md). | `TASK-OPS-05, 07, 10` (`FR-605`, `FR-606`) | `DONE` |
| **EP09-S5** | Admin Đối soát VietQR Thủ công, Hoàn tiền & Chiến dịch Promo (`ADM-04`, `ADM-05`) | `P1` *(VietQR Reconcile/Promo)* / `P2` *(Refund)* | APIs `GET /admin/transactions`, `GET /admin/transactions/export` (CSV kế toán/VAT), `POST /admin/transactions/{txId}/reconcile` (khớp tay sao kê VietQR idempotent), `POST /admin/transactions/{txId}/refund` (Stripe/VietQR + trừ ngược Credit), CRUD `/admin/promos` kèm thống kê hiệu quả, 2 loại mã `CREDIT_GRANT` / `STRIPE_DISCOUNT` (đồng bộ Stripe Coupon + PromotionCode, migration `0019`, CHECK chặt hơn ở `0020`; Host áp mã khi checkout Stripe, `POST /wallets/promo-preview` báo giá từng gói, giới hạn `20` lần kiểm tra mã/phút/Host dùng chung cho preview và checkout, thử lại thì expire phiên Stripe cũ, bấm hủy trên Stripe thì `POST /wallets/transactions/{txId}/cancel-checkout` trả lại lượt dùng mã ngay, cờ đối soát `PROMO_REUSED`). Xem kế hoạch chi tiết tại [admin-portal-plan.md](admin-portal-plan.md). | `TASK-OPS-06, 11`, `TASK-PAY-07` (`FR-607`, `FR-608`) | `DONE` |
| **EP09-S6** | Admin Live Rooms Force End, AI Kill-switch, Audit Logs & 6 Màn hình UI `/admin/*` (`ADM-06`) | `P2` | APIs `GET /admin/rooms/live`, `POST /admin/rooms/{id}/force-end`, `GET/PUT /admin/ai-providers/killswitch` (hạ nhanh AWS/Azure Speech `vi-VN` sang `Text-only`), `GET/PUT /admin/system/banner`, `GET /admin/system/workers`, `GET /admin/audit-logs`, `GET /admin/audit-logs/export`, `GET /health/banner`; triển khai đủ 6 màn hình `SCR-ADM-01..06` trong `apps/web/src/app/(admin)/admin/*` với `AdminGuard` & Confirm Reason Modal. Xem kế hoạch chi tiết tại [admin-portal-plan.md](admin-portal-plan.md). | `TASK-OPS-12..13`, `TASK-UI-12..13` (`FR-609`) | `DONE` |
| **EP09-S7** | Diễn giả mất kết nối: Tự kết nối lại, Giữ âm thanh 3 phút & Bù biên bản (`03` mục 2.6) | `P1` | FE `audio-ingest-client.ts`: 5 lần tự thử cách `5s` → popup thủ công + thử nền `15s`, bộ đệm 3 phút tiếng nói (bỏ im lặng, báo khoảng mất), luồng bù nhịp `1×` với cờ `backfill` (bit 2) + `BACKFILL_START/END`; BE: phiên Transcribe bù riêng, câu bù upsert `transcript_log` không TTS, `BACKFILL_ACK/DONE`, `ingest_online` + `SPEAKER_STATUS`, `backfillVersion` cho Listener, tự `PAUSE` khi offline `15 phút`, không đo cước khi mất kết nối và với luồng bù. *Đã có Phase 1 (`feat/ingest-backfill-ep09-s7`): `FLAG_BACKFILL`, bộ đệm 3 phút lọc im lặng + báo khoảng mất, luồng bù 2 chiều BE/FE (`BackfillSession`, `BACKFILL_START/ACK/DONE/END`, `backfill_version`, không TTS/metering, giới hạn theo khoảng mất kết nối `room:{roomId}:backfill_gaps` để không bị lạm dụng thành STT/MT miễn phí, thử lại khi STT bù lỗi), UI `SCR-03` (tiến độ đệm, Tạm dừng khi OFFLINE, toast bù, `beforeunload` chỉ khi còn audio chưa tới server, ngừng ghi đệm khi `PAUSED`, `4409` giữ tồn đọng tới khi biết phòng `PAUSED`/`ENDED`). Phase 2 (`feat/ingest-speaker-status-ep09-s7`): `ingest_online` + `ingest_seen_at_ms`, `SpeakerStatusWatcher` mỗi Task gửi `SPEAKER_STATUS` (đúng cả khi Task ingest crash), `SUBSCRIBED.speakerStatus/backfillVersion`, `SpeakerOfflineWorker` tự `PAUSE` sau `15 phút` với `ROOM_STATE_CHANGED.reason = SPEAKER_OFFLINE`, `pausedAtMs` chặn bù phần nói lúc tạm dừng, cờ `backfill` trong `transcript_log`/REST/`master.json`, Listener `SCR-04` (banner Diễn giả, nhãn "bổ sung", hydrate lại khi `backfillVersion` tăng, thông báo tạm dừng).* | `TASK-OPS-14`, `TASK-UI-15`, `FR-301`, `FR-505` | `DONE` |

---

## 4. Lộ trình Phát hành theo 3 Phiên bản (Release Milestones)

1. **Release `v1.0` — MVP Commercial Launch (`P0`)**:
   - Auth Email/OTP (`DONE`) + Profile/Settings/Avatar/VAT/Change Password (`DONE`, nối `entitlements` & 3 ngăn Credit sau `EP03-S0`)
   - 4 gói & `EntitlementGuard` (`EP03-S0`) + Ví Credit 3 ngăn (`EP03-S1`) + VietQR (`EP03-S3`) + Lịch sử Nạp/Sử dụng (`EP03-S5`)
   - Room Lifecycle, Mic Check Lobby & Guest Join (`EP04-S2..S4`) + AudioWorklet/WS Ingest (`EP05-S1..S3`)
   - Realtime AI Pipeline + Multi-Provider TTS `vi-VN` + Host Studio + Listener View (`EP06-S1..S5`)
   - Per-Second Credit Billing & Quota Control (`EP07-S1..S3`) + Live Sync & Export `.txt`/`.srt` (`EP08-S1..S2`) + CD (`EP01-S4`).
2. **Release `v1.1` — Growth & Retention (`P1`)**:
   - Stripe Subscription/Top-up (`EP03-S2`), Auto Top-up (`EP03-S4`), VAT Invoice PDF (`EP03-S5`), Social SSO (`EP02-S4`), GDPR Delete (`EP02-S5`/`EP08-S2`), Scheduled Rooms + Profanity Filter + TTS Voice Selection (`EP04-S5`), Bedrock AI Summary (`EP08-S3..S4`), Deep Health Check (`EP09-S2`).
3. **Release `v2.0` — Enterprise Scale (`P2`)**:
   - Multi-Speaker Co-Host & White-label Branding (`EP04-S5`), Session Analytics PDF (`EP08-S4`), Zero-Downtime 0ms `SIGTERM` Handover & Crash Replay (`EP09-S1`), CloudWatch Alarms (`EP09-S2`), System Admin Portal (`EP09-S3..S6`).
