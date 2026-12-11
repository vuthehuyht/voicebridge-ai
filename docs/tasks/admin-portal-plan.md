# Kế hoạch Triển khai System Admin Portal (`ADM-02` → `ADM-06`)

- **Trạng thái tài liệu**: `ACTIVE` (Cập nhật: 2026-12-11)
- **Phạm vi**: Hoàn thiện 5 phân hệ System Admin Portal còn lại (`FR-605`..`FR-609`, `SCR-ADM-02`..`SCR-ADM-06`) cùng các tính năng vận hành thực chiến tích hợp gọn vào từng phân hệ.
- **Tài liệu liên quan**:
  - [02-functional-specifications.md](../specs/02-functional-specifications.md) (`FR-604`..`FR-609`)
  - [04-api-websocket-and-ui-specs.md](../specs/04-api-websocket-and-ui-specs.md) (`SCR-ADM-01`..`SCR-ADM-06` & `/api/v1/admin/*`)
  - [epics-and-sub-epics.md](epics-and-sub-epics.md) (`EP09-S3`..`EP09-S6`)
  - [implementation-tasks-roadmap.md](implementation-tasks-roadmap.md) (`TASK-OPS-08`..`13`, `TASK-UI-12`..`13`)

---

## 1. Tổng quan & Nền tảng hiện có (`ADM-01` — `DONE`)

- **Backend (`EP09-S3`)**:
  - Dependency `require_admin` (`403 ADMIN_ACCESS_REQUIRED`) kiểm tra `user.role == "ADMIN"` & `status == "ACTIVE"`.
  - `AdminAuditService.record(...)` ghi bất biến vào `admin_audit_logs` (bắt buộc `reason` dài `3..1000` ký tự, lưu `before_json`, `after_json`, `ip_address`; DB có trigger chặn `UPDATE`/`DELETE`).
  - Bảng `pricing_configs` (kèm seed v1 và unique active index) và `GET /api/v1/admin/stats/overview`.
- **Frontend (`SCR-ADM-01`)**:
  - Route `/admin` nằm dưới `apps/web/src/app/(admin)/layout.tsx` (`AdminGuard` xác thực qua `getMe()`, proactive token refresh, re-check qua `subscribeAuthSession`).
  - Dùng chung `AdminSessionContext`, `AdminShell`, `AdminConfirmReasonModal`, `apps/web/src/lib/admin-api.ts`, và từ điển VI/EN `apps/web/src/lib/i18n/messages/admin.ts`.

---

## 2. Chiến lược triển khai (Phương án 1 — Vertical Slice, 5 Phase / 10 PR)

Triển khai tuần tự theo từng phân hệ (`ADM-02` → `ADM-03` → `ADM-04` → `ADM-05` → `ADM-06`). Mỗi phân hệ tách làm **2 PR nhỏ**: **Backend (`PR xA`)** trước → **Frontend (`PR xB`)** sau, giúp mỗi PR gọn, dễ review theo `AGENTS.md §4.6–4.7` và dùng được ngay sau khi merge.

- **Tổ chức Backend**:
  - Tách `apps/backend/app/api/v1/admin.py` thành package `apps/backend/app/api/v1/admin/` gồm `__init__.py`, `stats.py`, `hosts.py`, `pricing.py`, `payments.py`, `promos.py`, `operations.py`.
  - Tách service & schema theo domain: `services/admin_*_service.py`, `schemas/requests/admin_*.py`, `schemas/responses/admin_*.py` (không dùng barrel re-export trong `schemas/`).
- **Tổ chức Frontend**:
  - Trang đặt trong `apps/web/src/app/(admin)/admin/*`, component theo domain trong `apps/web/src/components/admin/`, API client trong `apps/web/src/lib/admin-api.ts` (hoặc tách `lib/admin/` nếu lớn), i18n trong `apps/web/src/lib/i18n/messages/admin.ts`.

---

## 3. Chi tiết 5 Phase (`Phase 1` → `Phase 5`)

### Phase 1 — `ADM-02`: Quản lý Host 360°, Ví Thủ công & Anti-Abuse (`FR-605`) `[DONE]`

#### PR 1A — Backend (`ADM-02`)
- `GET /api/v1/admin/hosts`: tìm kiếm theo `email`/`fullName`/`hostId`, lọc `planCode` & `status`, phân trang.
- `GET /api/v1/admin/hosts/{hostId}`: Hồ sơ 360° gồm profile + thông tin VAT, `subscriptions`, ví 3 ngăn (`promo_credits`, `plan_credits`, `topup_credits`) + `wallet_promo_grants`, giao dịch gần đây, danh sách phòng + `transcript_share_links`.
- `POST /api/v1/admin/hosts/{hostId}/status`: chuyển `SUSPENDED` / `ACTIVE` (kèm `reason`). Khi `SUSPENDED`: gọi Cognito `GlobalSignOut`, thêm user vào Redis token blocklist, và đóng an toàn các phòng đang `ACTIVE` của Host.
- `POST /api/v1/admin/hosts/{hostId}/subscription`: gán / gia hạn gói thủ công cho khách Enterprise B2B (`planCode`, `durationDays`, `reason`).
- `POST /api/v1/admin/wallets/{hostId}/adjust`: cộng / trừ Credit thủ công theo ngăn (`bucket: PROMO | PLAN | TOPUP`, `creditsDelta`, `expiresDays`, `reason`), ghi `credit_ledger (ADMIN_ADJUSTMENT)` và đồng bộ Redis wallet cache.
- `GET/PUT /api/v1/admin/anti-abuse/domains`: quản lý blocklist `disposable_email_domains`, đồng thời hỗ trợ xem/gỡ IP đang bị rate-limit cho gói `FREE`.
- **Tích hợp vận hành thực chiến**:
  - `GET/DELETE /api/v1/admin/anti-abuse/deleted-cooldowns`: tra cứu & gỡ sớm cooldown 7 ngày trong `deleted_account_records` khi khách xóa nhầm tài khoản (ghi audit log).
  - `POST /api/v1/admin/rooms/{roomId}/retry-export`: kích hoạt lại xuất S3 biên bản khi `room_transcripts.export_status = FAILED` (reset trạng thái outbox về `PENDING`).
  - `DELETE /api/v1/admin/share-links/{linkId}`: thu hồi khẩn cấp link chia sẻ (`FR-409`) bị rò rỉ hoặc vi phạm từ Hồ sơ 360° của Host.

#### PR 1B — Frontend (`SCR-ADM-02`)
- `/admin/hosts`: bảng danh sách Host + bộ lọc + tab Anti-Abuse (blocklist email rác, IP rate-limit, và gỡ cooldown `deleted_account_records`).
- `/admin/hosts/[id]`: Hồ sơ 360° của Host với các modal thao tác (`Suspend/Unsuspend`, `Assign B2B Plan`, `Adjust Wallet 3 Buckets`, `Retry Export`, `Revoke Share Link`) dùng chung `AdminConfirmReasonModal`.
- **Static Export (`output: "export"`)**: cấu hình placeholder `_` cho dynamic route `/admin/hosts/[id]` và kiểm tra rule rewrite trên Amplify tương tự `/dashboard/rooms/[roomId]`.

---

### Phase 2 — `ADM-03`: Quản trị 4 Gói, Entitlements, Credit Packs & Bảng Giá Động (`FR-606`) `[DONE]`

#### PR 2A — Backend (`ADM-03`)
- `GET/PUT /api/v1/admin/plans/{code}`: chỉnh giá cố định, `monthlyCredits`, `topupBonusPct`, `isActive` và JSON `entitlements`; tự động invalidate Redis cache `host:*:entitlements` để có hiệu lực `< 1s`.
- `GET/PUT /api/v1/admin/credit-packs/{code}`: chỉnh giá cố định, `baseCredits`, `isActive` của `PACK_S`, `PACK_M`, `PACK_L`.
- `GET/PUT /api/v1/admin/pricing`: quản lý bảng đơn giá Credit động (`STT`/`MT`/`TTS`/`Listeners`/`AI Summary`) và tỷ giá `USD -> VND`. Mỗi lần cập nhật tạo version mới trong `pricing_configs`, đóng `effective_to` bản cũ và cập nhật Redis — đảm bảo không làm sai lệch lịch sử đối soát các phiên đã chạy trước đó.

#### PR 2B — Frontend (`SCR-ADM-03`)
- `/admin/plans-pricing`: 3 tabs rõ ràng:
  1. 4 Gói cố định & JSON `entitlements` (có validate schema trước khi lưu).
  2. 3 Top-up Credit Packs (`PACK_S`/`M`/`L`).
  3. Bảng đơn giá Credit động, tỷ giá `USD -> VND` và lịch sử phiên bản `pricing_configs`.

---

### Phase 3 — `ADM-04`: Đối soát Thanh toán, Khớp tay VietQR & Hoàn tiền (`FR-607`) `[DONE]`

#### PR 3A — Backend (`ADM-04`)
- `GET /api/v1/admin/transactions`: tra cứu `payment_transactions` toàn sàn (lọc theo cổng `STRIPE`/`VIETQR`, trạng thái, `txCode`/email, khoảng ngày).
- `POST /api/v1/admin/transactions/{txId}/reconcile`: khớp lệnh VietQR thủ công (`bankRefCode`, `reason`) với `SELECT ... FOR UPDATE` idempotent, kích hoạt gói hoặc cộng `topup_credits` + ghi `credit_ledger` & `admin_audit_logs`.
- `POST /api/v1/admin/transactions/{txId}/refund`: gọi Stripe Refund API (với giao dịch Stripe) hoặc đánh dấu hoàn tiền VietQR, trừ ngược Credit tương ứng, ghi `credit_ledger (REFUND)` & `admin_audit_logs`.
- **Tích hợp vận hành thực chiến**:
  - `GET /api/v1/admin/transactions/export`: xuất CSV đối soát kế toán kèm thông tin xuất hóa đơn VAT từ `user_profiles` (tên công ty, MST, địa chỉ).

#### PR 3B — Frontend (`SCR-ADM-04`)
- `/admin/payments`: bảng giao dịch toàn sàn + bộ lọc + nút **Export CSV** + Modal **Khớp tay VietQR** (nhập mã sao kê `bankRefCode`) + Modal **Hoàn tiền Stripe/VietQR** (kèm `AdminConfirmReasonModal`).

---

### Phase 4 — `ADM-05`: Quản lý Mã Khuyến mãi & Hiệu quả Chiến dịch (`FR-608`) `[DONE]`

#### PR 4A — Backend (`ADM-05`)
- `GET/POST/PATCH /api/v1/admin/promos`: tạo, sửa, bật/tắt mã Promo tức thì và tổng hợp thống kê chiến dịch từ `promo_redemptions` & `wallet_promo_grants` (số lượt đổi, tổng Credit đã tặng, tỷ lệ Credit thực dùng vs hết hạn).

#### PR 4B — Frontend (`SCR-ADM-05`)
- `/admin/promos`: bảng danh sách mã Promo kèm chỉ số hiệu quả chiến dịch, modal Tạo/Sửa mã và nút bật/tắt nhanh có ghi `reason`.

---

### Phase 5 — `ADM-06`: Vận hành Live, AI Kill-switch & Audit Logs (`FR-609`) `[DONE]`

#### PR 5A — Backend (`ADM-06`)
- `GET /api/v1/admin/rooms/live`: danh sách phòng đang `ACTIVE` toàn sàn (Host, sĩ số listener, ngôn ngữ TTS, burn rate, thời lượng).
- `POST /api/v1/admin/rooms/{roomId}/force-end`: đóng khẩn cấp phòng đang chạy (`reason`), flush giây lẻ cuối cùng, đóng WebSocket & giải phóng tài nguyên (`< 1s`).
- `GET/PUT /api/v1/admin/ai-providers/killswitch`: xem tỷ lệ lỗi `5xx` của AWS AI & Azure Speech (`vi-VN`), bật/tắt cờ `ai:provider:killswitch` trên Redis để hạ nhanh về `Text-only` theo provider/ngôn ngữ.
- `GET /api/v1/admin/audit-logs`: tra cứu nhật ký bất biến `admin_audit_logs` (phân trang, lọc theo `adminId`, `action`, `targetType`, khoảng thời gian).
- **Tích hợp vận hành thực chiến**:
  - `GET/PUT /api/v1/admin/system/banner`: bật/tắt banner thông báo bảo trì/sự cố toàn sàn lưu trên Redis (kèm endpoint public nhẹ cho FE đọc khi hiển thị thông báo).
  - `GET /api/v1/admin/system/workers`: tổng hợp sức khỏe nền gồm số lượng `room_transcripts` đang `export_status = FAILED` và số Redis billing journals chưa flush.
  - `GET /api/v1/admin/audit-logs/export`: xuất CSV nhật ký kiểm toán theo bộ lọc hiện tại.

#### PR 5B — Frontend (`SCR-ADM-06`)
- `/admin/operations`: 3 tabs:
  1. **Live Rooms**: danh sách phòng `ACTIVE` + nút **Force End Room**.
  2. **AI Health, Kill-switch & System Ops**: tỷ lệ `5xx` + công tắc Kill-switch `Text-only`, cấu hình **System Banner** và thẻ **Worker Health**.
  3. **Audit Logs**: bảng tra cứu bất biến, drawer/modal xem diff `before_json` / `after_json` và nút **Export CSV**.

---

## 4. Tiêu chuẩn kỹ thuật & Kiểm thử xuyên suốt

- **Audit Trail bắt buộc**: 100% endpoint ghi/sửa (`POST`/`PUT`/`PATCH`/`DELETE`) trong `/api/v1/admin/*` bắt buộc gọi `AdminAuditService.record(...)` trong cùng transaction ACID.
- **Idempotency & Concurrency**: Các thao tác tài chính (`reconcile`, `refund`, `wallets/adjust`) khóa dòng `FOR UPDATE` và dùng unique constraint/ledger entry chống xử lý trùng.
- **Chất lượng code (`AGENTS.md §4.6–4.7`)**: Giữ function gọn (`C901 <= 12`, `PLR0915 <= 50`), không duplicate logic giữa các router/service, tách module theo domain.
- **Test 1:1 & Spec-Code Sync**: Mọi file nguồn mới/sửa đều phải có unit/API/component test tương ứng (`pytest`, `vitest`, `pnpm lint`, `pnpm typecheck`, `NEXT_OUTPUT_EXPORT=true pnpm build`), và cập nhật trạng thái trong `docs/specs/*`, `docs/tasks/*`, `AGENTS.md` trước khi merge mỗi PR.

---

## 5. Hạng mục để giai đoạn sau (Phase v2+ / YAGNI)

Các tính năng mở rộng sau chủ động tách khỏi phạm vi hiện tại để giữ kiến trúc 1 vai trò `ADMIN` gọn nhẹ:
- Phân quyền Admin nhiều vai trò (RBAC: SuperAdmin / Finance / Support / Ops).
- Lưu raw webhook payload & màn hình Replay webhook Stripe/VietQR.
- Giao diện cấp/thu hồi quyền `ADMIN` trực tiếp & bắt buộc 2FA riêng cho Admin.
- Gửi lại email giao dịch / hóa đơn VAT từ chi tiết thanh toán.
