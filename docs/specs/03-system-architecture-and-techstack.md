# Thiết kế Kiến trúc Hệ thống, HA/Zero-Downtime & Tech Stack (System Architecture & Technical Design)

- **Mã tài liệu**: `DOC-03-SAD`
- **Phiên bản**: `2.3` (Frontend chuyển sang AWS Amplify Hosting; ALB chỉ phục vụ Backend; Route 53 + ACM custom domain; CD gắn label `deploy:dev`/`deploy:prod`; Azure Speech gộp vào `make deploy-dev|prod`)
- **Ngày cập nhật**: 2026-11-29
- **Tài liệu liên quan**:
  - [01-business-requirements-and-billing.md](../specs/01-business-requirements-and-billing.md)
  - [02-functional-specifications.md](../specs/02-functional-specifications.md)
  - [epics-and-sub-epics.md](../tasks/epics-and-sub-epics.md)

---

## 1. Kiến trúc Tổng thể trên AWS (Single-AZ Optimized Architecture)

### 1.1. Nguyên lý Thiết kế Cốt lõi
1. **Tách biệt hoàn toàn tầng Ingest (Nhận âm thanh) và tầng Fan-out (Phát kết quả)**:
   - **Tầng Ingest & AI Orchestration**: Sử dụng cụm container **Amazon ECS Fargate** (State-recoverable qua Redis) để duy trì kết nối gRPC/HTTP2 streaming liên tục với các dịch vụ AI của AWS.
   - **Tầng Fan-out (1.000 người nghe/phòng)**: Sử dụng hoàn toàn dịch vụ Serverless **AWS AppSync Events** (cho phụ đề JSON realtime) kết hợp **Amazon CloudFront + S3** (cho các đoạn âm thanh TTS). Nhờ đó, kết nối của 1.000 người nghe không bao giờ bị ảnh hưởng khi tầng Compute phía sau co giãn hoặc gặp sự cố. *(Lộ trình: trước khi AppSync được cắm vào ở giai đoạn 5, Listener nhận phụ đề qua WebSocket backend với Room Subtitle Bus chạy được trên mọi ECS Task — xem mục 2.4.)*
2. **Triển khai Single-AZ (1 Availability Zone) tối ưu chi phí và độ trễ**:
   - Toàn bộ các thành phần Compute & In-memory State trong VPC (**ECS Fargate Tasks** và **ElastiCache Redis**) được đặt chung trong **1 Availability Zone duy nhất** (ví dụ: `ap-southeast-1a`).
   - Triệt tiêu **100% chi phí băng thông chéo AZ (Cross-AZ Data Transfer = $0)** khi Worker liên tục ghi/đọc Audio Ring Buffer trên Redis, đồng thời đạt độ trễ mạng nội bộ `< 1ms`.
   - Tính sẵn sàng cao (HA) trong 1 AZ được đảm bảo bằng cách luôn duy trì tối thiểu **2 ECS Fargate Tasks** chạy độc lập cùng chia sẻ trạng thái qua Redis.

### 1.2. Sơ đồ Kiến trúc Hệ thống Chi tiết

```mermaid
flowchart TB
    subgraph Clients["Tầng Client (Web / Mobile SDK)"]
        Speaker["🎤 Speaker Client\n(Opus/PCM 16kHz + SeqID)\nLocal Ring Buffer (5s)"]
        Listeners["🎧 1..1.000 Listener Clients\n(AppSync WebSocket Subscriber)\nAdaptive Audio Queue"]
    end

    subgraph Edge_Serverless["Tầng AWS Edge & Serverless Fan-out"]
        Amplify["AWS Amplify Hosting\n(Next.js 15 SSR - dev.<domain> / <domain>)"]\n        ALB["AWS Application Load Balancer (AZ-a)\napi-dev.<domain> / api.<domain>\nHTTPS 443 (ACM) -> ECS Backend (FastAPI)"]
        AppSync["AWS AppSync Events\n(Serverless WebSocket Pub/Sub)\nTopic: rooms/{id}/lang/{code}"]
        CDN["Amazon CloudFront + S3\n(TTS Audio 24h & Transcript Exports 90d)"]
    end

    subgraph VPC_SingleAZ["AWS VPC — Single Availability Zone (ap-southeast-1a)"]
        subgraph ECS_Cluster["Amazon ECS Fargate Cluster (Single-AZ)"]
            subgraph BackendService["ECS Service: backend (Python 3.12 FastAPI + uvloop Docker)\nAuto-Scaling: 2..20 Tasks (REST API + WS Ingest + Async Workers)"]
                Task1["FastAPI Task #1"]
                Task2["FastAPI Task #2"]
            end
        end
        Redis[("Amazon ElastiCache for Redis\n(Single-AZ Node)\n- Audio Ring Buffer (10s)\n- Active TTS Listeners Counter\n- Host Wallet Balance")]
    end

    subgraph AWS_AI["Tầng AWS Native AI Pipeline"]
        Transcribe["Amazon Transcribe Streaming\n(HTTP/2 Bi-directional Stream)"]
        Translate["Amazon Translate\n(Parallel N-Language MT)"]
        Polly["Multi-Provider Neural TTS\nAmazon Polly (Primary)\n+ Azure AI Speech southeastasia (vi-VN, th-TH, id-ID)"]
        Bedrock["Amazon Bedrock\n(Claude 3.5 Haiku / Nova Lite)\nOn-Demand AI Meeting Summary"]
    end

    subgraph Data_Storage["Tầng Persistent Data & Auth"]
        Cognito["Amazon Cognito\n(Host User Pool + JWKS RS256)"]
        Postgres[("Amazon RDS PostgreSQL 16\n(18 bảng ACID: users, user_profiles, deleted_account_records,\nplans, subscriptions, credit_packs, credit_ledger,\nwallets, wallet_promo_grants, payment_transactions,\npromo_codes, promo_redemptions,\nrooms, room_transcripts, transcript_share_links, usage_ledger,\npricing_configs, admin_audit_logs)")]
    end

    %% Luồng Ingest & Web
    Speaker == "1. HTTPS / WSS (/api, /ws)" ==> ALB
    Listeners -. "HTTPS (UI)" .-> Amplify
    Listeners -. "HTTPS (REST /api)" .-> ALB
    ALB ==> Task1
    ALB -. "Hot Failover / Load Share" .-> Task2
    Task1 <-->|"XADD / XRANGE (<1ms)"| Redis
    Task2 <-->|"XADD / XRANGE (<1ms)"| Redis

    %% Luồng AI
    Task1 == "2. PCM Stream" ==> Transcribe
    Transcribe == "3. Partial/Final Text" ==> Task1
    Task1 == "4. Translate N Langs" ==> Translate
    Task1 == "5. Synthesize Speech" ==> Polly
    Task1 -- "6a. PutObject (.mp3 / Exports)" --> CDN
    Task1 -. "6c. Asyncpg ACID Ledger / Billing" .-> Postgres
    Task1 -. "7. Generate AI Summary" .-> Bedrock

    %% Luồng Fan-out
    Task1 == "6b. Publish JSON Event" ==> AppSync
    AppSync == "8a. Push Subtitle (<50ms)" ==> Listeners
    CDN == "8b. Fetch Audio / Transcript" ==> Listeners
```

---

## 2. Thiết kế Cơ chế HA, Auto-Scaling & Zero-Downtime

### 2.1. Kịch bản 1: Container xử lý âm thanh bị sập đột ngột (Crash / OOM Failover)
Khi `ECS Task #1` đang xử lý câu nói dở dang của Speaker mà bị crash:
1. **Phát hiện nhanh (`ackTimeoutMs = 2.000ms` hoặc đóng socket tức thì)**: Giao thức WebSocket giữa Speaker Client và ECS Task sử dụng cơ chế xác nhận `ACK` mỗi `500ms`. Khi socket đóng hoặc quá `2.000ms` (4 chu kỳ ACK) không nhận được thông điệp nào từ server, ACK watchdog chủ động đóng socket và Speaker Client lập tức kết nối lại (attempt 1 delay `0ms`) qua ALB kèm `lastCommittedSeq`.
2. **Tiếp quản & Khôi phục từ Redis Ring Buffer**:
   - ALB định tuyến kết nối mới vào `ECS Task #2` (đang chạy sẵn trong cùng `AZ-a`).
   - `ECS Task #2` truy vấn Redis key `room:{id}:ingest_state` để lấy `last_committed_seq` và `last_received_seq`.
   - `ECS Task #2` đọc các frame tiếng nói từ `last_committed_seq + 1` đến `last_received_seq` trong Redis Stream `room:{id}:audio_buffer` và replay ở nền vào một phiên **Amazon Transcribe Streaming** riêng theo nhịp `1×` thời gian thực (AWS khuyến nghị gửi gần thời gian thực, gửi nhanh hơn có thể bị `LimitExceededException`); phần âm thanh này không tính cước lần hai. Luồng live mở phiên Transcribe chính và nhận frame mới từ Speaker Client ngay, không phải đợi replay (`app/ws/ingest_replay.py`).
   - **Kết quả**: Câu đang nói dở vẫn được nhận diện và dịch trọn vẹn, không mất chữ nào; 1.000 người nghe không hề bị mất câu nhờ `/subscribe` + `afterSeq`.

### 2.2. Kịch bản 2: Thu hẹp hệ thống (Scale-In) hoặc Cập nhật phần mềm (Rolling Deploy) *(Implemented — `EP09-S1`)*
Để đảm bảo **0ms gián đoạn** khi tắt một container chủ động:
1. **ECS Task Scale-in Protection** *(Follow-up khi bật multi-task Auto Scaling)*: Các Task đang có `active_speaker_streams > 0` sẽ gọi `UpdateTaskProtection(protectionEnabled=true)` để Auto Scaling ưu tiên tắt các Task rảnh.
2. **Giao thức Chuyển giao Chủ động (Make-Before-Break Handover)**:
   - Khi Task nhận tín hiệu `SIGTERM` (`stopTimeout = 120s`), `DrainCoordinator` (`app/core/lifecycle.py`) đánh dấu `DRAINING`: `/api/v1/health` trả `503`, các kết nối `/ingest` và `/subscribe` mới bị từ chối với mã `1012` (`WS_CLOSE_SERVICE_RESTART`), và toàn bộ `/subscribe` cục bộ được yêu cầu đóng bằng `1012` để listener tự reconnect sang Task khác kèm `afterSeq`.
   - Với các phiên `/ingest` đang chạy: Task đợi câu đang nói kết thúc (`isFinal = true`, tối đa `drain_utterance_timeout_seconds = 8s`), flush STT & flush billing (không đóng phòng), rồi gửi `{"event": "PREPARE_HANDOVER", "resumeFromSeq": last_committed_seq + 1, "reason": "TASK_DRAINING"}` về cho Speaker Client.
   - Speaker Client giữ nguyên kết nối cũ (`retiringWs` / `Conn A`) trong khi mở kết nối mới (`Conn B`) tới một Task khỏe mạnh khác trên ALB và đệm tạm các frame mới phát sinh trong lúc chờ.
   - Ngay khi `Conn B` gửi `STREAM_ACK` đầu tiên, Speaker Client gửi nối tiếp các frame còn lại qua `Conn B` và đóng `Conn A` (`1000`). Nếu `Conn B` lỗi hoặc quá `handoverTimeoutMs` (`5s`), client tự fallback về luồng reconnect tiêu chuẩn kèm đệm 3 phút.

### 2.3. Cấu hình Auto-Scaling cho ECS Fargate
- **Kích thước mỗi Task**: `1 vCPU`, `2 GB Memory` (hỗ trợ tối đa `30` luồng Speaker đồng thời/Task).
- **Min Capacity**: `2 Tasks` (luôn chạy trong `AZ-a` để sẵn sàng Failover).
- **Max Capacity**: `20 Tasks` (hỗ trợ tới `600` phòng hội thảo đồng thời).
- **Quy tắc Scale Out**: Thêm `+2 Tasks` ngay khi `Average ActiveStreamsPerTask >= 20` hoặc `CPU Utilization >= 60%` trong 60 giây.
- **Quy tắc Scale In**: Giảm `-1 Task` khi `Average ActiveStreamsPerTask <= 5` liên tục trong 10 phút.

### 2.4. Kịch bản 3: Fan-out Phụ đề qua nhiều ECS Task & Listener Reconnect không mất câu (Room Subtitle Bus — Giai đoạn 1)

> **Trạng thái triển khai**: đã có **bus đa Task** (`app/ws/subtitle_bus.py`), **`TranscriptLog` (`ZSET` `room:{roomId}:transcript_log`)** + ghi/commit nguyên tử `Final` bằng Lua (bước 1–2), **lấy bù phía server theo `afterSeq` + `CATCHUP_TRUNCATED`**, **`RESYNC` cục bộ khi relay reconnect** (kèm đóng `4409` nếu phòng đã kết thúc), và **đóng `1013`** khi hàng đợi đầy vì `Final` (bước 6). Bus chỉ chạy ở `dev`/`staging`/`production`; `local`/`test` chạy 1 process nên dùng hub cục bộ. **Chưa làm** ở giai đoạn 1: giới hạn `2` kết nối/`listener_id` (`FR-202`) xuyên Task (hiện tính trong từng Task) và AppSync Events client (giai đoạn 5). Trong giai đoạn chuyển tiếp (1 release), ingest ghi kép List cũ `live_transcripts` và đọc fallback khi ZSET rỗng.

> Đây là giai đoạn 1 trong lộ trình "zero downtime, không mất data trong meeting": **(1) Subtitle Bus + Listener resume** → (2) Host ingest reconnect & bù âm thanh khi mất kết nối (mục 2.6) + handover `SIGTERM` → (3) Chốt data sau sự cố (billing, transcript, trạng thái phòng) → (4) Infra best-effort (ElastiCache replica + failover, ALB) → (5) Cắm AppSync Events vào `SubtitlePublisher` cho phòng Broadcast lớn. Trong giai đoạn 1–4, Listener nhận phụ đề qua WebSocket của backend (`/ws/v1/rooms/{roomId}/subscribe`); AppSync (mục 1.1) là đích đến của giai đoạn 5 và dùng lại nguyên phần log + resume dưới đây.

#### 2.4.1. Vấn đề cần giải quyết
- **Fan-out chỉ chạy trong 1 process**: `RoomSubtitleHub` (`app/ws/subtitle_hub.py`) là pub/sub in-memory. Với `backend_desired_count >= 2`, Listener được ALB đưa vào Task khác với Task đang chạy ingest của Host sẽ không nhận được phụ đề nào.
- **Reconnect không có con trỏ resume**: Listener rớt kết nối rồi nối lại sẽ mất vĩnh viễn các câu phát ra trong lúc mất kết nối.
- **Cửa sổ mất câu khi Task chết**: Ingest hiện commit `last_committed_seq` **trước** khi ghi câu `Final` vào log. Task chết giữa hai bước → audio không được replay (đã commit) nhưng câu cũng không có trong log.
- **Listener chậm bị mất câu `Final`**: Hàng đợi 256 phần tử của mỗi subscriber (`RoomSubtitleHub._enqueue()`) ưu tiên giữ câu `Final`: khi đầy sẽ đẩy bỏ phần tử `Partial` (`isFinal is False`) cũ nhất trước qua `_evict_oldest_partial()`; nếu trong hàng đợi không có `Partial` mà gói mới đến là `Partial` thì bỏ qua gói mới (`return False`), chỉ bỏ phần tử cũ nhất khi cả hàng đợi lẫn gói mới đều là non-`Partial` (`Final`/control).
- **Log hiện tại**: Redis List `room:{roomId}:live_transcripts` đọc toàn bộ (`LRANGE 0 -1`) mỗi lần truy vấn và chỉ gia hạn TTL khi có câu mới (phòng `PAUSED` lâu hơn TTL sẽ mất lịch sử).

#### 2.4.2. Mục tiêu, Ngoài phạm vi & Anti-goal
- **Mục tiêu**:
  - Listener nối vào **bất kỳ** Task nào cũng nhận đủ mọi câu `Final` của phòng.
  - Sau **bất kỳ** sự cố nào trong phạm vi (FE mất mạng, Task phục vụ Listener chết/deploy, Task ingest chết, kết nối Pub/Sub của một Task bị rớt, Listener chậm), client **tự động lấy bù** toàn bộ câu `Final` đã lỡ, không cần thao tác tay. Lịch sử hiển thị không bị xoá khi reconnect.
  - Vào phòng muộn hoặc F5 vẫn thấy toàn bộ lịch sử của phòng đang hoạt động (giữ hành vi `FR-402` hiện có).
- **Ngoài phạm vi giai đoạn 1**: replay câu `Partial` (`isFinal=false`, chỉ có giá trị tức thời); phát lại âm thanh TTS của các câu đã lỡ (chỉ lấy bù văn bản); handover phía Host (giai đoạn 2); Redis HA / Redis sập toàn bộ (giai đoạn 4); AppSync (giai đoạn 5).
- **Anti-goal**: Một Listener chậm hoặc lỗi không bao giờ được làm chậm hay chặn việc phát phụ đề cho các Listener khác.

#### 2.4.3. Nguyên tắc thiết kế: Durable Log + Live Bus at-most-once + Cursor Catch-up
- **Log bền (nguồn sự thật)**: mọi câu `Final` được ghi vào Redis **trước khi** được coi là đã xử lý. Log không bao giờ mất câu trong phạm vi Redis còn sống.
- **Bus realtime có thể mất tin**: Redis Pub/Sub chỉ để giao câu nhanh (`< 50ms`); tin bị lỡ được bù từ log. Đây cũng chính là ngữ nghĩa của AppSync Events (không có replay), nên đổi transport ở giai đoạn 5 không phải sửa logic lấy bù.
- **Con trỏ (cursor)**: dùng `seqStart` của câu `Final` — đã tăng đơn điệu theo phòng (seq audio của Host, giữ liên tục qua reconnect/handover) và là khoá lọc mà `GET /api/v1/rooms/{roomId}/transcripts?afterSeq=` đang dùng. Không thêm ID mới.
- **Giao ít nhất một lần, hiển thị đúng một lần**: server có thể gửi trùng; client gộp theo `segmentId` (câu `Final` ghi đè `Partial`, bản tin TTS follow-up chỉ bổ sung `ttsAudioUrl`).

#### 2.4.4. Thành phần Backend
1. **`TranscriptLog`** (thay `LiveTranscriptStore`):
   - Redis `ZSET` `room:{roomId}:transcript_log`, `score = seqStart`, `member` = JSON `{segmentId, seqStart, seqEnd, startTimeMs, endTimeMs, sourceLang, sourceText, translations{lang: text}, ts}` — `startTimeMs`/`endTimeMs` là mốc kể từ lúc phiên bắt đầu do server tính (bù lệch đồng hồ máy Host, xem `04` mục 3.2), là nguồn duy nhất cho mốc thời gian hiển thị trên UI và trong mọi file xuất.
   - Ghi kiểu **upsert theo `seqStart`**: `ZREMRANGEBYSCORE key seqStart seqStart` + `ZADD key seqStart member` (kèm ghi kép List cũ trong giai đoạn chuyển tiếp 1 release, bỏ ở release sau ≥ 12h).
   - Đọc: `ZRANGEBYSCORE key (afterSeq +inf LIMIT 0 limit` (`O(log N + M)` thay vì đọc cả List).
   - TTL `12h` (bằng `room:{roomId}:meta`), gia hạn ở **mỗi lần ghi câu và mỗi lần chuyển trạng thái phòng** (`PAUSE`/`RESUME`/`START`). Worker đóng gói S3 (`FR-406`, `master.json`) đọc từ key này; `END_ROOM` không xoá key mà chỉ gia hạn, key bị xoá sau khi export `READY` (mục 2.5).
   - **Tương thích khi rolling deploy**: trong 1 release, ingest ghi kép sang List cũ `room:{roomId}:live_transcripts` và đường đọc fallback sang List cũ nếu `ZSET` rỗng (`ZCARD == 0`); release kế tiếp (cách ≥ 12h) xoá List cũ.
2. **Sửa thứ tự commit trong ingest (chống mất câu)**: khi có câu `Final`: dịch N ngôn ngữ (`asyncio.gather`) → **một Lua script `_LUA_COMMIT_FINAL`** (upsert `transcript_log` + ghi kép List cũ + tăng đơn điệu `HSET last_committed_seq`, dùng Lua thay `MULTI` vì `last_committed_seq` cần so sánh rồi mới ghi) → publish lên bus → (nền) TTS. Dịch lỗi vẫn ghi log với `translations = {}` (client hiển thị văn bản gốc).
   - Task chết **trước** `_LUA_COMMIT_FINAL`: seq chưa commit → failover ở mục 2.1 replay audio → câu được tạo lại.
   - Task chết **sau** `_LUA_COMMIT_FINAL`, trước khi publish: Listener không nhận realtime nhưng lấy bù được từ log.
   - Cắt bớt `audio_buffer` (trim stream) là dọn dẹp best-effort, chạy sau Lua.
3. **`SubtitlePublisher`** (interface) — `publish(room_id, event)`:
   - Bản giai đoạn 1: `RedisSubtitlePublisher` → `PUBLISH room:{roomId}:subtitles <json>` (1 kênh/phòng; envelope `{"kind": "segment", "targetLang", "payload"}` hoặc `{"kind": "room", "payload"}`; Task lọc theo ngôn ngữ cục bộ). `PUBLISH` lỗi (Redis gián đoạn) → giao thẳng cho hub cục bộ để Listener cùng Task vẫn nhận được. `local`/`test` dùng `LocalSubtitlePublisher` (giao thẳng hub).
   - Bản giai đoạn 5: `AppSyncSubtitlePublisher` → topic `rooms/{roomId}/lang/{langCode}`.
   - Client AppSync hiện tại (`integrations/appsync.py`, `get_appsync_client()`): `ENV=test` dùng `MockAppSyncClient`; môi trường khác dùng `AwsAppSyncEventsClient` khi cấu hình đủ `APPSYNC_ENDPOINT_URL` (`http`/`https`) và `APPSYNC_API_KEY`, nếu thiếu hoặc sai thì dùng `NoOpAppSyncClient` (không giữ event trong bộ nhớ). Terraform module `appsync` hiện vẫn tạo AppSync **GraphQL** API và ECS chưa nhận `APPSYNC_API_KEY`, nên dev/prod đang chạy no-op cho tới giai đoạn 5.
   - Sự kiện đi qua bus: `SUBTITLE_SEGMENT` (Partial, Final, TTS follow-up), sự kiện điều khiển của ingest (`GRACEFUL_DEGRADATION`, `QUOTA_EXHAUSTED`) và sự kiện phòng do `RoomService` phát khi đổi trạng thái qua REST (`CONFIG_UPDATED`, `ROOM_STATE_CHANGED`, `ROOM_ENDED`, payload kèm `event` + `roomId`).
   - Session ingest **chỉ publish qua bus**, không publish thẳng vào hub cục bộ nữa (một đường giao duy nhất, kể cả Listener ở cùng Task, tránh gửi trùng).
4. **`SubtitleRelay`** (1 instance/Task, khởi động trong lifespan):
   - Giữ **một** kết nối Redis Pub/Sub cho cả Task (client riêng, không `socket_timeout`, bật TCP keepalive). Relay tự gửi `PING` mỗi `10s` khi đang `SUBSCRIBE`; không nhận được tin hay `pong` nào trong `30s` thì coi là kết nối chết nửa vời (half-open) và reconnect. Lý do: health check của redis-py chỉ gửi `PING`, không chờ trả lời. `SUBSCRIBE` lỗi cũng ép reconnect để đăng ký lại đủ mọi phòng. `/subscribe` gọi `acquire_room` trước khi `accept` và `release_room` khi đóng. Hub cục bộ có subscriber đầu tiên của một phòng → `SUBSCRIBE room:{roomId}:subtitles`; subscriber cuối rời đi → `UNSUBSCRIBE` (đếm tham chiếu).
   - Nhận tin → `RoomSubtitleHub.publish(room, lang, payload)` để fan-out cho các WebSocket nối vào Task này. `RoomSubtitleHub` giữ vai trò fan-out cục bộ, không còn là nguồn phát.
   - Nhận `ROOM_ENDED` → đóng mọi subscriber cục bộ của phòng với mã `4409`.
   - **Kết nối Pub/Sub bị rớt**: reconnect có backoff (jitter, trần `10s`), `SUBSCRIBE` lại toàn bộ phòng đang có subscriber, sau đó kiểm tra trạng thái phòng từ PostgreSQL (`RoomRepository.get_statuses`): phòng đã `ENDED`/`CLOSED` trong lúc mất kết nối → đóng subscriber với `4409`; phòng còn mở → đẩy sự kiện nội bộ `RESYNC` tới mọi subscriber cục bộ để mỗi WebSocket tự lấy bù từ `TranscriptLog` theo `last_sent_final_seq` (mục 2.4.5). Mã `1012` chỉ còn dùng làm fallback nếu chính lần đọc `TranscriptLog` khi `RESYNC` gặp lỗi Redis.
5. **State trong RAM của mỗi subscriber** (chấp nhận được vì gắn với chính kết nối đó; mất kết nối thì client đã có cursor riêng): `lang`, hàng đợi, `last_sent_final_seq`.
6. **Listener chậm**: khi hàng đợi đầy, bỏ các `Partial` đang chờ trước; nếu vẫn đầy vì `Final` → đóng WebSocket với mã `1013 Try Again Later`. Client reconnect ngay và lấy bù, các Listener khác không bị ảnh hưởng.

#### 2.4.5. Bắt tay `/subscribe` không hở khoảng trống (gap-free handshake)
1. Xác thực và kiểm tra phòng/ngôn ngữ như hiện tại.
2. **Đăng ký vào hub trước** (`hub.subscribe(room, lang)` → relay `SUBSCRIBE`), để mọi tin realtime phát ra trong lúc lấy bù đều được giữ lại trong hàng đợi.
3. **Lấy bù** nếu có `afterSeq`: đọc `transcript_log` với `seqStart > afterSeq`, tối đa `500` câu, gửi từng câu dưới dạng `SUBTITLE_SEGMENT` kèm `"replay": true` theo ngôn ngữ đang chọn, cập nhật `last_sent_final_seq`. Nếu còn nhiều hơn → gửi `CATCHUP_TRUNCATED` với `nextAfterSeq`; client tải phần còn lại qua REST `GET /transcripts`.
4. Gửi `SUBSCRIBED` kèm `lastSeq` (= `last_sent_final_seq`) và `catchUpCount`.
5. Xả hàng đợi rồi vào vòng lặp realtime; **bỏ qua** các câu `Final` có `seqStart <= last_sent_final_seq` (đã gửi khi lấy bù).
- Vào phòng lần đầu (không có `afterSeq`): bỏ qua bước 3. Client mở WebSocket trước, giữ các tin đến, rồi hydrate lịch sử qua REST (`FR-402`) và gộp theo `segmentId`.
- `SWITCH_LANG`: không replay qua WebSocket; client hydrate lại lịch sử ngôn ngữ mới qua REST.

#### 2.4.6. Hành vi Client (`apps/web/src/lib/subtitle-subscriber.ts` + trang Listener/Host)
- **Cursor**: `lastFinalSeq` = `seqStart` lớn nhất trong các câu `Final` đã nhận (realtime, replay hoặc REST). Gửi `afterSeq=lastFinalSeq` ở mọi lần reconnect.
- **Reconnect không giới hạn số lần**: `delay = random(0, min(10s, 300ms × 2^n))` (full jitter), reset khi nhận `SUBSCRIBED`. Thử lại **ngay** khi trình duyệt phát `online` hoặc tab chuyển về `visible`.
- **Mã đóng không retry**: `4403` (không có quyền), `4404` (không có phòng), `4409` (phòng đã `ENDED` → tải bản chốt qua REST/S3). `4401` → làm mới token một lần rồi nối lại; vẫn lỗi thì báo "phiên đã hết hạn, vui lòng tham gia lại". `1013` và mọi mã khác → retry.
- **Heartbeat**: `PING` mỗi `20s`; không nhận được frame nào trong `45s` → chủ động đóng và reconnect (phát hiện kết nối treo nửa vời, đồng thời giữ kết nối sống dưới idle timeout `60s` của ALB).
- **UI**: không xoá phụ đề đã có khi reconnect; hiện trạng thái "Đang kết nối lại…" trong lúc mất kết nối; gộp câu theo `segmentId`.

#### 2.4.7. Ma trận sự cố & kết quả dữ liệu

| Sự cố | Điều xảy ra | Kết quả |
| :--- | :--- | :--- |
| Listener mất mạng vài giây đến vài phút | Reconnect có jitter, gửi `afterSeq` | Lấy bù đủ câu `Final` (trong TTL log, phòng chưa `ENDED`) |
| Task đang phục vụ Listener chết hoặc deploy | WS đóng `1006`/`1001` → ALB đưa sang Task khác | Lấy bù đủ, không cần sticky session |
| Task đang chạy ingest của Host chết | Host failover (mục 2.1); Listener ở Task khác giữ nguyên WS | Không mất câu nhờ thứ tự `_LUA_COMMIT_FINAL` trước, publish sau |
| Kết nối Pub/Sub của một Task bị rớt (kể cả half-open) | Relay subscribe lại, đóng `4409` phòng đã kết thúc, đẩy `RESYNC` cục bộ | Server tự lấy bù từ `TranscriptLog` theo cursor từng Listener (lỗi đọc mới đóng `1012` fallback REST) |
| Listener quá chậm | Đóng `1013` | Listener đó reconnect + lấy bù; người khác không bị ảnh hưởng |
| Phòng `ENDED` trong lúc Listener mất kết nối | Reconnect nhận `4409` | Client tải bản chốt qua REST/S3 |
| Redis sập toàn bộ | Ngoài phạm vi giai đoạn 1 (xem giai đoạn 4) | Phụ đề dừng; ingest trả `4503` như hiện tại |

#### 2.4.8. Tham số mặc định & Kiểm thử
- **Tham số**: giới hạn lấy bù `SUBSCRIBE_CATCHUP_LIMIT = 500` câu/lần trong `app/ws/v1/subscribe.py`; TTL log `12h` (`audio_ingest.transcript_ttl_seconds = 43200` trong `core/config.py`); `PING` `20s` / timeout `45s`; trần backoff `10s` (base `300ms`, full jitter); hàng đợi subscriber `256`; tham số relay trong `app/ws/subtitle_bus.py` (`PING` `10s` / timeout `30s`, trần backoff `10s`, lookup status timeout `5s`).
- **Kiểm thử bắt buộc**:
  - Đa instance: hai cặp `RoomSubtitleHub` + `SubtitleRelay` dùng chung một `fakeredis` (có Pub/Sub); Listener ở instance B nhận câu do session ingest ở instance A publish.
  - Reconnect kèm `afterSeq` nhận đủ, đúng thứ tự, không trùng các câu đã lỡ; trường hợp `CATCHUP_TRUNCATED`.
  - Giả lập lỗi giữa bước dịch và `MULTI` → seq không bị commit; giữa `MULTI` và publish → câu vẫn lấy bù được.
  - Hàng đợi đầy → `Partial` bị bỏ trước, `Final` đầy → đóng `1013`.
  - Relay rớt kết nối Pub/Sub → subscribe lại + `RESYNC` lấy bù.
  - FE: backoff không giới hạn có jitter, các mã không retry, heartbeat timeout, giữ lịch sử khi reconnect, gộp theo `segmentId`.

### 2.5. Kịch bản 4: Chốt Biên bản sau phiên không mất dữ liệu (Durable Transcript Export — `FR-406`, `FR-409`)

#### 2.5.1. Vấn đề cần giải quyết
- Nếu đóng gói biên bản bằng FastAPI `BackgroundTasks` (chạy trong chính process xử lý request `END_ROOM`), Task bị deploy/chết ngay sau `END_ROOM` sẽ làm mất việc đóng gói vĩnh viễn: không có retry, không có trạng thái để biết biên bản đã sẵn sàng hay chưa.
- Log câu `Final` trên Redis có TTL; nếu xoá log khi dọn Redis lúc `END_ROOM` hoặc để log hết hạn trước khi đóng gói xong, biên bản mất hẳn.

#### 2.5.2. Thiết kế: Outbox trên PostgreSQL + Worker có retry
1. **`END_ROOM` ghi outbox trong cùng transaction**: cập nhật `rooms.status = 'ENDED'` **và** `INSERT INTO room_transcripts (room_id, export_status = 'PENDING', expires_at = ended_at + transcriptRetentionDays của gói hiện tại) ON CONFLICT (room_id) DO NOTHING`. Hai việc cùng commit hoặc cùng rollback, nên không có phòng `ENDED` nào thiếu việc đóng gói.
2. **Giữ log Redis cho tới khi đóng gói xong**: `END_ROOM` **không** xoá `room:{roomId}:transcript_log` (mục 2.4.4), chỉ gia hạn TTL thêm `12h`. Log chỉ bị xoá sau khi export `READY`.
3. **Worker `workers/transcript_export_worker.py`** (khởi động trong lifespan như `credit_sweep_worker.py`, chạy được trên mọi ECS Task):
   - Mỗi `10s`: chọn tối đa `5` dòng `export_status = 'PENDING'`, hoặc `FAILED` có `export_attempts < 5` và `next_retry_at <= now()`, hoặc `PROCESSING` có `updated_at < now() - 5 phút` (Task trước chết giữa chừng) bằng `SELECT ... FOR UPDATE SKIP LOCKED` → đặt `PROCESSING`, `export_attempts += 1`, commit.
   - Đọc toàn bộ `transcript_log`, sinh `master.json` + **mọi** định dạng (`.txt`/`.md`, `.srt`, `.vtt`, `.csv` theo từng ngôn ngữ) — quyền gói chỉ được kiểm tra lúc tải (`exportFormats`), nên Host nâng gói sau phiên vẫn tải được.
   - Upload lên `s3://.../transcripts/{roomId}/` với key cố định (`master.json`, `transcript.txt`, `transcript.md`, `transcript.csv`, `srt/{lang}.srt`, `vtt/{lang}.vtt`; ghi đè an toàn khi chạy lại; `master.json` upload cuối cùng) → cập nhật các cột `s3_key_*`, `export_status = 'READY'` → `DEL transcript_log` → gửi thông báo SES "Biên bản sẵn sàng" (dedup bằng `dedup_key = transcript_ready:{roomId}`, TTL 30 ngày).
   - Lỗi: `export_status = 'FAILED'`, `export_error`, `next_retry_at = now() + 30s × 2^attempts`. Sau `5` lần thất bại thì dừng retry và log mức `ERROR` để cảnh báo vận hành.
   - Phòng không có câu nào (log rỗng nhưng `now - ended_at <= transcript TTL` `12h`) → vẫn `READY` với `master.json` có `totalSegments = 0`. Log Redis không tồn tại và đã quá `transcript TTL` → `FAILED` vĩnh viễn với `export_error = 'LOG_EXPIRED'` (`next_retry_at = NULL`).
4. **Đọc biên bản liền mạch**: `GET /transcripts` của phòng `ENDED` đọc `master.json` khi `READY` (trả `[]` ngay nếu `DELETED`); trước đó đọc thẳng `transcript_log` (vẫn còn trên Redis), nên không có khoảng trống giữa lúc kết thúc phòng và lúc đóng gói xong.
5. **Hết hạn & Xoá**: bước 6 của `CreditSweepWorker` (chạy mỗi giờ dưới sweep lock) chọn `expires_at <= now()` → xoá prefix S3 (`raise_on_partial_error=True`) + `summary_s3_key` (nếu nằm ngoài prefix) → xoá log Redis → thu hồi toàn bộ `transcript_share_links` → `export_status = 'DELETED'`. `DELETE /rooms/{id}/transcripts` (`FR-107`) dùng chung `TranscriptRetentionService.purge` để xoá ngay lập tức (idempotent `204`). Đường đọc (`/transcripts`, `GET /rooms/{id}`) và tải (`/transcripts/export`) coi biên bản đã quá `expires_at` là đã xoá kể cả khi vòng quét chưa chạy tới. S3 Lifecycle `380 ngày` chỉ là lưới an toàn, không phải cơ chế retention chính.

#### 2.5.3. Kiểm thử bắt buộc
- `END_ROOM` và outbox cùng commit/rollback; gọi `END_ROOM` lặp lại không tạo 2 dòng `room_transcripts`.
- Hai worker chạy song song không xử lý trùng một phòng (`SKIP LOCKED`); dòng `PROCESSING` bị treo quá `5 phút` được xử lý lại.
- Lỗi S3 → `FAILED` + backoff; dừng sau `5` lần; chạy lại không tạo file trùng.
- `GET /transcripts` của phòng `ENDED` trả đủ câu cả trước và sau khi export `READY`.
- Hết hạn / xoá GDPR → xoá S3, `DELETED`, link chia sẻ trả `404`.

### 2.6. Kịch bản 5: Diễn giả mất kết nối — Tự kết nối lại, Giữ âm thanh & Bù biên bản (Host Ingest Reconnect & Offline Backfill — Giai đoạn 2)

> Giai đoạn 2 của lộ trình ở mục 2.4. Áp dụng cho WebSocket ingest của Host/Speaker (`/ws/v1/rooms/{roomId}/ingest`). Handover chủ động khi `SIGTERM` (`FR-602`) và crash replay phía server (mục 2.1) giữ nguyên; mục này xử lý sự cố **phía client/mạng** (đổi Wi-Fi, 4G chập chờn, laptop ngủ, ALB/Task mất kết nối).

#### 2.6.1. Vấn đề cần giải quyết
- ~~Client chỉ thử lại `5` lần với backoff `300ms × 2^n` (tổng khoảng `9 giây`) rồi dừng hẳn ở trạng thái `ERROR`; mạng có trở lại cũng không tự nối.~~ **Đã sửa**: client làm theo chính sách mục 2.6.2 (trạng thái `OFFLINE` thử nền mỗi `15s`, `retryNow()`); `HostMicPanel` có banner đang kết nối lại, ô *"Mất kết nối âm thanh"* với nút **Thử lại ngay**, và nút **Kết nối lại** khi client đã dừng ở `ERROR`.
- Bộ đệm âm thanh cục bộ chỉ giữ `50` frame (`5 giây`) và lặng lẽ ghi đè frame cũ: mất mạng lâu hơn 5 giây là mất luôn phần Host đã nói.
- Nếu dồn toàn bộ âm thanh tồn đọng vào luồng live khi nối lại, server đẩy tuần tự vào Amazon Transcribe nên **phụ đề live bị trễ bằng đúng thời gian mất kết nối cho tới hết buổi**.

#### 2.6.2. Chính sách kết nối lại phía Client (`apps/web/src/lib/audio-ingest-client.ts`)
1. **5 lần tự động, cách nhau `5 giây`**: lần 1 thử ngay khi socket đóng, lần 2–5 mỗi `5s` (tổng khoảng `20 giây`). Trình duyệt phát `online` hoặc tab chuyển về `visible` → thử ngay lần kế tiếp thay vì đợi hết `5s`.
2. **Trong lúc tự thử**: banner không chặn thao tác trên `SCR-03` — *"Đang kết nối lại… Âm thanh vẫn đang được ghi lại (0:12)"*. Mic **vẫn tiếp tục thu**; mọi frame vào bộ đệm tồn đọng (mục 2.6.3).
3. **Hết 5 lần vẫn chưa được → Popup** *"Mất kết nối âm thanh"*:
   - Hiển thị âm thanh đã giữ / giới hạn (`1:24 / 3:00`) và cảnh báo khi sắp đầy.
   - Nút **"Thử lại ngay"** và **"Tạm dừng phòng"** (`POST /rooms/{id}/state` `PAUSE`; nếu chính request này lỗi mạng thì báo lỗi, không đổi trạng thái giao diện).
   - **Vẫn tự thử ở nền** mỗi `15 giây` và ngay khi có `online`/`visible`; kết nối được thì popup tự đóng và hiện toast *"Đã kết nối lại, đang bổ sung 1:24 âm thanh vào biên bản"*.
4. **Mã đóng**: `4401` → làm mới token rồi nối lại ngay, **không** tính vào 5 lần. `4403`/`4404` → dừng, báo lỗi. `4409` (phòng không ở `ACTIVE`) → dừng; phòng `ENDED` thì bỏ âm thanh tồn đọng và báo Host. `4408` (tự tạm dừng do im lặng) giữ hành vi hiện tại. `4410` (kết nối ingest mới hơn của cùng phòng đã giành lock) → dừng, không thử lại. Mọi mã khác (`1001`, `1006`, `4503`…) → thử lại theo chính sách trên.
5. Có âm thanh tồn đọng mà Host F5/đóng tab → cảnh báo `beforeunload` (âm thanh chỉ nằm trong RAM, đóng tab là mất).

#### 2.6.3. Bộ đệm âm thanh tồn đọng phía Client (`audio-ring-buffer.ts`)
- **Giới hạn theo thời lượng `3 phút`**, chỉ tính frame có tiếng nói (`isSpeech`) cộng `300ms` đệm trước/sau mỗi đoạn nói để STT có ngữ cảnh; frame im lặng còn lại bị bỏ. Tối đa `1.800` frame (`~5,8 MB` PCM 16kHz 16-bit Mono), chỉ giữ trong RAM.
- **Đầy thì bỏ phần cũ nhất** và ghi lại khoảng bị mất (`lostFromTs`–`lostToTs`) để báo Host *"Âm thanh từ 10:32 đến 10:33 không được lưu do mất kết nối quá lâu"*; không còn ghi đè âm thầm.
- Frame chỉ bị xoá khỏi bộ đệm khi server xác nhận đã chốt (`STREAM_ACK.lastCommittedSeq` cho luồng live, `BACKFILL_ACK.committedSeq` cho luồng bù).

#### 2.6.4. Hai luồng sau khi kết nối lại: Live + Bù (Backfill)
1. **Xác định phần tồn đọng**: sau handshake, server gửi `STREAM_ACK.lastReceivedSeq = L`. Các frame trong bộ đệm có `seq > L` được thu **trước** khi socket mở là phần tồn đọng `[fromSeq, toSeq]`.
2. **Tồn đọng `≤ 2 giây`** → gửi lại thẳng vào luồng live như hiện tại (độ trễ tăng tối đa 2s, không cần luồng bù).
3. **Tồn đọng `> 2 giây`** → **luồng bù**:
   - Client gửi `{"type": "BACKFILL_START", "backfillId", "fromSeq", "toSeq", "frameCount"}`, rồi gửi các frame tồn đọng kèm cờ `FLAG_BACKFILL` (`bit 2`) theo nhịp **`1×` thời gian thực** (10 frame/giây), xen kẽ với frame live và tạm hoãn khi `WebSocket.bufferedAmount > 64 KB` để luồng live không bị nghẽn. Gửi hết → `{"type": "BACKFILL_END", "backfillId"}`.
   - **Luồng live chạy ngay lập tức** với các frame mới (`seq > toSeq`); server chấp nhận vì `seq > L`, nên phụ đề live không bị trễ.
   - Nhịp `1×` là mặc định an toàn vì chưa xác minh Amazon Transcribe Streaming có nhận âm thanh nhanh hơn thời gian thực hay không. Chỉ tăng hệ số (`backfill_send_rate`, cấu hình phía client) sau khi đã xác minh.
4. **Server (`app/ws/audio_ingest.py`)**:
   - Mỗi phiên ingest có tối đa **1** luồng bù đang chạy; khoảng tồn đọng mới phát sinh trong lúc đang bù sẽ được client xếp hàng, gửi `BACKFILL_START` kế tiếp sau `BACKFILL_DONE`.
   - **Không tin khoảng client khai báo** (luồng bù miễn phí, `app/ws/backfill_gaps.py`): khi handshake, server ghi một *khoảng mất kết nối* `room:{roomId}:backfill_gaps` bắt đầu từ `last_received_seq + 1` tại thời điểm frame live cuối (`last_frame_at_ms`), và đóng nó ngay trước frame live đầu tiên của phiên mới. Client đánh số mọi frame `100ms` (kể cả im lặng), nên độ rộng `seq` của khoảng bị chặn theo thời gian offline thực (+`2s` dung sai), phần thừa bị cắt về các `seq` mới nhất. `BACKFILL_START` phải nằm trọn trong một khoảng (sai → `BACKFILL_OUT_OF_RANGE`); số frame đưa vào STT mỗi khoảng tối đa `1.800 + 300` (dư cho gửi lại sau khi rớt mạng, hết → `BACKFILL_BUDGET_EXHAUSTED`); số frame mỗi luồng không vượt `frameCount` (`BACKFILL_FRAME_LIMIT`); frame `seq ≤` mốc đã chốt `Final` của khoảng được bỏ qua. Ngân sách và mốc chốt lưu ở Redis nên kết nối lại không mở thêm ngân sách mới. Lỗi frame bù tính vào bộ đếm frame lỗi liên tiếp (`20` → đóng socket).
   - Frame có `FLAG_BACKFILL` phải nằm trong `[fromSeq, toSeq]` đã khai báo (sai → `ERROR BACKFILL_OUT_OF_RANGE`), **không** ghi vào Redis `audio_buffer` (để không đẩy frame live ra khỏi `MAXLEN ~ 100`), **không** cập nhật `last_received_seq`/`last_committed_seq` của luồng live.
   - Mở một **phiên Amazon Transcribe riêng** cho luồng bù. Câu `Final` → dịch N ngôn ngữ (`asyncio.gather`) → upsert `transcript_log` theo `seqStart` (tự nằm đúng vị trí thời gian vì `seqStart` nhỏ hơn các câu live đã có) → publish `SUBTITLE_SEGMENT` kèm `"backfill": true` lên Room Subtitle Bus. **Không gọi TTS** (đọc lại câu của vài phút trước vừa vô nghĩa vừa tốn chi phí).
   - Mỗi `500ms` gửi `{"event": "BACKFILL_ACK", "backfillId", "committedSeq"}` (`seqEnd` lớn nhất đã chốt `Final`) để client xoá frame.
   - Nhận `BACKFILL_END` → (task nền, không chặn vòng nhận frame live) báo hết câu cho phiên Transcribe bù, đợi câu `Final` cuối, đóng phiên, gửi `{"event": "BACKFILL_DONE", "backfillId", "fromSeq", "toSeq", "segmentCount", "backfillVersion"}`, `HINCRBY room:{roomId}:meta backfill_version 1` và publish `BACKFILL_COMPLETED {backfillVersion}` lên bus. Nếu phiên Transcribe bù lỗi trước khi chốt hết khoảng → gửi `ERROR STT_STREAM_ERROR {backfillId, committedSeq}` thay cho `BACKFILL_DONE`; client giữ phần chưa chốt, thử lại sau `5s` (tối đa `3` lần) rồi báo khoảng âm thanh bị mất.
   - Thời điểm câu bù lấy từ bảng `seq → timestamp` riêng của luồng bù (không dùng chung với luồng live, vốn xoá mốc khi chốt `Final`); câu bù chỉ ghi ZSET `transcript_log`, không ghi List cũ `live_transcripts` (List chỉ đúng khi nối theo thứ tự `seq`).
5. **Rớt kết nối giữa lúc đang bù**: server đóng phiên Transcribe bù; các câu đã chốt được giữ (upsert idempotent). Client giữ các frame có `seq > committedSeq` cuối cùng, khi nối lại thì khai báo khoảng mới `fromSeq = committedSeq + 1` với `backfillId` mới. Vì chỉ gửi lại từ sau câu `Final` đã chốt nên không sinh câu trùng.
6. **Trạng thái phòng**: luồng bù chỉ chạy khi phòng `ACTIVE`. Phòng `PAUSED` → client giữ tồn đọng (vẫn giới hạn 3 phút) và **ngừng ghi đệm** (lời nói lúc tạm dừng không tính cước nên không bao giờ được bù), `RESUME` rồi mới bù; tắt mic lúc `PAUSED` cũng giữ tồn đọng. Server không tin client: `PAUSE` ghi `pausedAtMs` (epoch ms) vào `room:{roomId}:state` — giữ lần `PAUSE` **sớm nhất** kể từ lần cuối thấy Diễn giả online (`ingest_seen_at_ms`, Lua nguyên tử), để chuỗi `PAUSE`/`RESUME`/`PAUSE` lúc Diễn giả offline vẫn dừng ở lần đầu. Khi handshake, nếu `pausedAtMs ≥` thời điểm mở khoảng mất kết nối thì khoảng đó dừng tính thời gian ở `pausedAtMs` (`ends_at_ms`). Client đánh số frame theo thời gian thực từ `from_seq`, nên khi khoảng có `ends_at_ms` mà quá rộng, server cắt **phần `seq` mới nhất** (`to_seq = from_seq + allowed − 1`) — đó chính là phần nói lúc tạm dừng — thay vì giữ phần mới nhất như khoảng không có `PAUSE`. Nhờ vậy client (kể cả bị sửa đổi, hoặc offline nên không biết phòng đã tạm dừng) không bù được phần nói lúc tạm dừng. Socket đóng `4409` (phòng không `ACTIVE`) → client giữ tồn đọng và trang đọc lại phòng: `PAUSED` giữ, `ENDED` bỏ tồn đọng và báo Host.

#### 2.6.5. Trạng thái Diễn giả cho Listener & Lấy bù câu bổ sung
- **Phát hiện online/offline** (`app/ws/speaker_presence.py`): phiên ingest `SET room:{roomId}:ingest_online <ownerId> EX 5` và ghi `ingest_seen_at_ms` (epoch ms) vào `room:{roomId}:ingest_state` ngay khi handshake và ở mỗi nhịp `STREAM_ACK` (`500ms`); khi đóng phiên thì xoá key theo kiểu compare-and-delete (kết nối mới hơn đã giữ key thì không xoá). Mỗi ECS Task chạy một `SpeakerStatusWatcher` poll `1s` key này cho các phòng có Listener nối vào chính Task đó và gửi `{"event": "SPEAKER_STATUS", "roomId", "status": "RECONNECTING" | "ONLINE"}` thẳng tới Listener local mỗi khi trạng thái đổi (cả lần thấy đầu tiên), và gửi lại trạng thái không đổi mỗi `15s` (Diễn giả nối lại dưới `1s` có thể lọt giữa hai lần poll, khiến Listener vào đúng lúc đó nhận `RECONNECTING` từ `SUBSCRIBED` mà không ai sửa). Client cũng tự về `ONLINE` khi nhận câu phụ đề live (không `replay`/`backfill`). `RECONNECTING` chỉ khi `room:{roomId}:state.status = ACTIVE` mà key vắng mặt (phòng `PAUSED`/`ENDED` không có banner). Thiết kế này thay cho ý tưởng "vòng đo cước 1 giây phát sự kiện": vòng đo cước chạy **bên trong** phiên ingest nên chết cùng Task ingest; watcher độc lập vẫn báo đúng khi Task ingest crash (key tự hết hạn sau `5s`) và không cần thêm traffic Pub/Sub.
- **Listener UI**: banner *"Diễn giả hiện chưa kết nối…"* theo `SPEAKER_STATUS` (trạng thái ban đầu lấy từ `SUBSCRIBED.speakerStatus`; câu chữ trung tính vì banner cũng hiện khi vừa `START` mà Host chưa bật mic hoặc Host chủ động rời trang); thông báo tạm dừng theo `ROOM_STATE_CHANGED` và `SUBSCRIBED.roomStatus` (sự kiện bus có thể bị lỡ lúc Listener mất kết nối, nên handshake nhắc lại trạng thái phòng); câu `backfill` được chèn đúng vị trí theo `seqStart` với nhãn nhỏ *"bổ sung"* (cả trang Host lẫn Listener), không phát TTS. `backfill: true` được lưu trong `transcript_log`, trả về ở REST `GET /transcripts` và ghi vào `master.json`.
- **Cursor không bao phủ câu bù**: con trỏ `lastFinalSeq` (mục 2.4.6) là `seqStart` lớn nhất, nên câu bù (có `seqStart` nhỏ hơn) bị lỡ trong lúc Listener mất kết nối sẽ không được lấy bù theo `afterSeq`. Giải pháp: `SUBSCRIBED` trả thêm `backfillVersion` (`room:{roomId}:meta.backfill_version`, `0` nếu chưa có); giá trị đầu tiên client nhận chỉ là mốc (lịch sử lúc vào phòng đã đủ). Về sau, `SUBSCRIBED` hoặc `BACKFILL_COMPLETED` mang version lớn hơn mốc → hydrate lại toàn bộ lịch sử qua REST `GET /transcripts` và gộp theo `segmentId`; client giữ cờ "chờ hydrate toàn bộ" tới khi một lần tải `afterSeq = 0` thực sự gộp xong, nên lần hydrate mới hơn (ví dụ `CATCHUP_TRUNCATED`, vốn huỷ lần cũ) cũng tải từ đầu thay vì làm mất câu bù. Sự kiện hiếm, chi phí chấp nhận được. Đọc Redis lỗi thì `SUBSCRIBED` bỏ qua cả hai trường, client giữ trạng thái cũ.
- **Tự tạm dừng khi Diễn giả offline quá lâu** (`app/workers/speaker_offline_worker.py`): `SpeakerOfflineWorker` chạy mỗi `30s` (khoá Redis `lock:cron:speaker_offline` sống trọn một chu kỳ và không bao giờ nhả sớm, nên N Task vẫn chỉ quét 1 lần mỗi chu kỳ), duyệt các phòng `ACTIVE` trong PostgreSQL và đọc presence theo lô `200` phòng mỗi pipeline Redis. Phòng không có `ingest_online` và dấu hiệu cuối của Diễn giả — `max(ingest_seen_at_ms, segmentStartedAt)` (mốc bắt đầu đoạn `ACTIVE` hiện tại, dùng khi Diễn giả chưa từng kết nối kể từ `START`/`RESUME`) — đã quá `15 phút` (bằng ngưỡng im lặng `FR-302`/`TASK-AUD-08`) → `PAUSE` qua `RoomService` với `reason = "SPEAKER_OFFLINE"`; sự kiện `ROOM_STATE_CHANGED` mang `reason` để Listener hiện thông báo riêng. Không có mốc nào thì bỏ qua. Ngay trước khi `PAUSE` worker kiểm tra lại `ingest_online` (Host có thể vừa nối lại); Host vừa tự `PAUSE`/`END_ROOM` giữa lúc quét thì lỗi chuyển trạng thái được bỏ qua; lỗi của một phòng (DB, Redis) chỉ log, không dừng lượt quét các phòng khác. Cấu hình `SPEAKER_OFFLINE_ENABLED`, `SPEAKER_OFFLINE_INTERVAL_SECONDS` (`30`), `SPEAKER_OFFLINE_THRESHOLD_SECONDS` (`900`).

#### 2.6.6. Tính cước khi mất kết nối (`FR-505`)
- **Chỉ đo cước khi WebSocket ingest đang kết nối**: vòng đo cước `RoomBillingSession` chạy bên trong phiên ingest, nên khi Diễn giả mất kết nối (cũng là lúc `room:{roomId}:ingest_online` vắng mặt) không có gì được đo, kể cả `listener_seconds` dù Listener vẫn đang mở trang. Không cần kiểm tra thêm key này trong vòng đo cước.
- **Luồng bù không tính cước**: `audio_seconds` và `mt_chars` sinh ra từ frame `FLAG_BACKFILL` bị loại khỏi metering (không có TTS). Hệ thống chịu chi phí AWS của phần bù, giới hạn tự nhiên bởi bộ đệm `3 phút`/khoảng mất kết nối.
- Giới hạn thời lượng phòng theo gói (`maxRoomDurationMinutes`, tính theo thời gian phòng `ACTIVE`) giữ nguyên, không đổi trong giai đoạn này.

#### 2.6.7. Tham số mặc định & Kiểm thử
- **Tham số**: `5` lần tự thử cách `5s`; thử nền mỗi `15s`; bộ đệm `3 phút` tiếng nói (`1.800` frame) + đệm `300ms`; ngưỡng gửi thẳng vào live `2s`; nhịp gửi bù `1×`; ngưỡng `bufferedAmount` `64 KB`; `ingest_online` TTL `5s`; tự tạm dừng khi offline `15 phút`.
- **Kiểm thử bắt buộc**:
  - FE: đúng 5 lần cách `5s` rồi mới hiện popup; `online`/`visible` thử ngay; `4401` làm mới token không tính lượt; các mã dừng hẳn; popup tự đóng khi nối lại được nhờ thử nền.
  - FE: bộ đệm bỏ frame im lặng, đầy thì bỏ phần cũ nhất và báo khoảng mất; chỉ xoá frame khi có ACK; cảnh báo `beforeunload`.
  - FE: tồn đọng `≤ 2s` gửi thẳng, `> 2s` đi luồng bù đúng nhịp, nhường luồng live khi `bufferedAmount` cao.
  - BE: frame bù ngoài khoảng bị từ chối; frame bù không vào `audio_buffer` và không đổi `last_received_seq`/`last_committed_seq`; câu bù nằm đúng vị trí trong `transcript_log`, không gọi TTS, không vào metering.
  - BE: rớt kết nối giữa lúc bù → nối lại bù tiếp từ `committedSeq + 1` mà không sinh câu trùng; chỉ 1 luồng bù mỗi phiên.
  - BE: `SPEAKER_STATUS` được phát cả khi Task ingest crash; offline `15 phút` → tự `PAUSE`; Listener có `backfillVersion` cũ → hydrate lại đủ câu bù.

---

## 3. Thiết kế Giao thức & Cấu trúc Dữ liệu (Data Structures & Schemas)

### 3.1. Giao thức Khung Âm thanh Nhị phân (WebSocket Binary Audio Frame)
Speaker Client gửi các frame âm thanh mỗi `100ms` (PCM 16kHz, 16-bit, Mono = `3.200 bytes` hoặc Opus `~400 bytes`) theo cấu trúc:

```text
 0                   1                   2                   3
 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1 2 3 4 5 6 7 8 9 0 1
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                        seq_id (UInt32)                        |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                                                               |
+                     timestamp_ms (UInt64)                     +
|                                                               |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|  codec (UInt8)|  flags (UInt8)|        reserved (UInt16)      |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
|                    Audio Payload (Variable)                   |
|                         (PCM / Opus)                          |
+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+-+
```
- `codec`: `1` = PCM 16kHz 16-bit Mono, `2` = Opus 16kHz *(hiện tại ingest chỉ chấp nhận `codec = 1` và từ chối `codec = 2` cho đến khi triển khai server-side Opus decoder để tránh sai lệch đơn giá tính cước PCM 32000 B/s)*.
- `flags`: Bit `0` = `is_speech` (kết quả từ VAD tại client), Bit `1` = `end_of_turn`, Bit `2` = `backfill` *(frame âm thanh tồn đọng gửi bù sau khi kết nối lại, mục 2.6)*.

### 3.2. Thiết kế Cấu trúc Dữ liệu trên Amazon ElastiCache (Redis)

| Redis Key Pattern | Kiểu dữ liệu | TTL | Mục đích sử dụng |
| :--- | :--- | :---: | :--- |
| `room:{roomId}:meta` | `HASH` | 12h | Lưu thông tin nhanh của phòng: `hostId`, `mode`, `sourceLang`, `targetLangs` (JSON), `status`, `activeWorkerId`, `backfill_version` *(số lần bù biên bản đã hoàn tất, mục 2.6.4)*. |
| `room:{roomId}:audio_buffer` | `STREAM` | 3600s | Lưu cuốn chiếu tối đa `100` entries gần nhất (`MAXLEN ~ 100`, tương ứng 10 giây âm thanh) gồm `seq`, `ts`, `codec`, `flags`, `vad`, `rx` (giờ server nhận frame, ms) và `data` (PCM) để phục vụ Hot-Failover: khi Host kết nối lại, phiên ingest mới đọc các frame tiếng nói `last_committed_seq < seq ≤ last_received_seq` (bỏ frame có `rx` cũ hơn `60s`) và replay chúng ở nền trên một phiên Transcribe **riêng**, nhịp `1×` thời gian thực, không tính cước lần hai, trong khi luồng live chạy ngay (client gửi lại các seq này sẽ bị bỏ qua do trùng). Mỗi lần câu `Final` được commit, các frame có `seq ≤ last_committed_seq` bị cắt khỏi stream bằng Lua (`XTRIM MINID`, best-effort; lỗi thì để `MAXLEN` tự đẩy ra). |
| `room:{roomId}:checkpoint` | `HASH` | 12h | Lưu `last_received_seq` và `last_committed_seq` (mốc frame của câu `Final` gần nhất đã dịch xong). |
| `room:{roomId}:transcript_log` | `ZSET` | 12h | Log bền các câu `Final` của phòng đang hoạt động (`score = seqStart`, member = JSON câu gốc + mọi bản dịch). Nguồn lấy bù cho Listener reconnect / vào muộn / F5 (mục 2.4). Gia hạn TTL ở mỗi lần ghi và mỗi lần chuyển trạng thái phòng. Thay thế List `room:{roomId}:live_transcripts` (giữ `live_transcripts` làm key legacy ghi kép/fallback đọc khi ZSET rỗng trong 1 release). |
| `room:{roomId}:backfill_gaps` | `STRING` (JSON) | 12h | Tối đa `5` khoảng mất kết nối gần nhất của Diễn giả (`from_seq`, `to_seq`, `opened_at_ms`, `committed_seq`, `fed_frames`, `ends_at_ms` = `pausedAtMs` nếu phòng bị `PAUSE` trong lúc offline) giới hạn luồng bù miễn phí theo thời gian offline thực (mục 2.6.4). Chỉ Task giữ `ingest_owner` ghi. |
| `room:{roomId}:subtitles` | Pub/Sub channel | — | Bus realtime at-most-once phát `SUBTITLE_SEGMENT` / `ROOM_ENDED` / `ROOM_STATE_CHANGED` (và `BACKFILL_COMPLETED` — mục 2.6) tới mọi ECS Task có Listener của phòng (mục 2.4). `SPEAKER_STATUS` không đi qua bus: `SpeakerStatusWatcher` của từng Task tự poll `ingest_online` (mục 2.6.5). |
| `room:{roomId}:ingest_online` | `STRING` | 5s | *(Mục 2.6.5)* Id kết nối đang giữ WebSocket ingest, gia hạn mỗi nhịp `STREAM_ACK` `500ms` (kèm `ingest_seen_at_ms` trong `room:{roomId}:ingest_state`), xoá compare-and-delete khi đóng phiên. Vắng mặt = Diễn giả mất kết nối: `SpeakerStatusWatcher` gửi `SPEAKER_STATUS`, quá `15 phút` thì `SpeakerOfflineWorker` tự `PAUSE`. `PAUSE` còn ghi `pausedAtMs` vào `room:{roomId}:state` để giới hạn luồng bù (mục 2.6.4). |
| `room:{roomId}:tts_count` | `HASH` | 12h | Lưu số người nghe đang bật loa theo từng ngôn ngữ (ví dụ: `{"en-US": 42, "ja-JP": 15, "ko-KR": 0}`). Worker đọc key này trước khi gọi Polly. Billing tick mỗi `1s` prune Listener quá `90s` không heartbeat (chịu được browser throttle ~60s ở tab nền; trade-off: tab đóng đột ngột giữ slot tối đa `90s`) và tính lại key này; khi thoát `GRACEFUL_DEGRADATION` key được dựng lại từ Listener đang active. |
| `room:{roomId}:lang_count` | `HASH` | 12h | Lưu tổng số người nghe đang chọn từng `preferredLang` (bất kể bật/tắt TTS) phục vụ `FR-408` ở độ phức tạp `O(số ngôn ngữ)` mỗi tick `1s`. Cập nhật nguyên tử khi join, heartbeat đổi ngôn ngữ và prune stale listener (tự lazy-seed từ `listener_meta` nếu phòng khởi tạo trước khi có key này). |
| `host:{hostId}:entitlements` | `STRING` (JSON) | 15m | Cache `planCode` và object `entitlements` của gói Subscription hiện tại phục vụ `EntitlementGuard` (`< 1ms`), tự invalidate khi nâng/hạ gói. |
| `wallet:{hostId}:credits` | `HASH` | 24h (gia hạn mỗi lần trừ) | Số dư Credit 3 ngăn thời gian thực (`promo`, `plan`, `topup`, `total`) kèm `version` = `wallets.version` của snapshot PostgreSQL dùng để seed, trừ realtime mỗi 1 giây theo Per-Second Metering và flush ACID xuống PostgreSQL. Lua trừ tiền **không bao giờ tự tạo key**: nếu key mất (eviction, hết TTL, thay node Redis) thì tick billing seed lại từ PostgreSQL trừ đi phần đã trừ trên Redis nhưng chưa flush của phòng đó, thay vì coi là số dư `0` và đóng phòng `QUOTA_EXHAUSTED`. Mọi thay đổi số dư ngoài billing (mua/gia hạn gói, `customer.subscription.deleted`, top-up, promo, sweep hết hạn promo / hạ gói FREE) chỉ cộng **delta từng ngăn** (`PG mới − PG cũ`) vào hash bằng Lua nguyên tử, **không bao giờ ghi đè** bằng số dư PostgreSQL (sẽ xoá mất tới 15s khoản trừ chưa flush) và không tạo lại key nếu không có phòng live; Lua lấy tổng live mới = tổng live cũ + tổng delta, rồi chia lại các ngăn bằng cách trừ phần chưa flush (`tổng PG mới − tổng live mới`) vào số dư PG mới theo thứ tự `promo -> plan -> topup`, đúng như lần flush kế tiếp sẽ trừ ở PostgreSQL. Delta mang `wallets.version` của chính lần commit đó (không đọc lại wallet sau commit): bỏ qua nếu hash đã được seed từ version đó trở lên (snapshot đã gồm thay đổi, tránh cộng 2 lần); khi áp thì nâng trường `applied` = version lớn nhất đã áp. |
| `wallet:{hostId}:seed_floor` | `STRING` | 300s | Version thấp nhất mà một lần seed `wallet:{hostId}:credits` được phép dùng. Delta đến khi chưa có phòng live (không có hash) ghi `max(floor, version)` thay vì tạo key; lần seed nào đọc PostgreSQL ở version thấp hơn floor bị từ chối và phải đọc lại PostgreSQL, nên thay đổi commit giữa lúc phòng đọc snapshot và lúc seed không bị mất. Khi phòng cuối cùng `release_room` xoá hash (Lua nguyên tử `SREM` + `SCARD` + `DEL`), floor được nâng lên `max(version, applied)` của hash bị xoá. Sau 3 lần đọc lại mà vẫn dưới floor (floor không thuộc version nào đã commit), lần cuối vẫn seed từ PostgreSQL và ghi log lỗi thay vì để phòng không có ví (sẽ bị đóng vì hết Credit). |
| `wallet:{hostId}:journal:<roomId>` | `HASH` | 7 ngày (gia hạn mỗi lần ghi) | Journal usage của phòng đã trừ trên Redis nhưng chưa flush xuống PostgreSQL: `credits_cents`, `audio_us`, `mt_chars`, `mt_partial_chars`, `tts_chars`, `listener_seconds`, `fanout_events`, `peak_listeners` (giữ `max`), `l:<lang>` (người-giây theo ngôn ngữ), `started_at`, `last_at`, và `s:<sessionId>` = seq batch cuối mỗi `RoomBillingSession` đã ghi vào. Mỗi tick `1s` cộng usage của tick vào đây **trong cùng script Lua** trừ `wallet:{hostId}:credits` (cùng hash slot `{hostId}`), nên Task crash chỉ mất tối đa phần đo được kể từ tick gần nhất thay vì tới `15s`. Flush đổi tên key sang `...:journal_inflight:<roomId>` kèm `token` ngẫu nhiên (claim), ghi một dòng `usage_ledger` mang `flush_token = token`, commit, rồi mới xoá claim (ack). Claim chưa ack (crash, commit lỗi, bị huỷ) được trả lại cho lần flush sau; unique `flush_token` biến lần ghi lặp thành no-op. Phiên ingest mới của phòng khôi phục journal trước khi seed ví (có claim nào thì seed lại từ PostgreSQL); mọi lần chuyển trạng thái phòng qua REST (`START`/`PAUSE`/`RESUME`/`END_ROOM`) cũng khôi phục trước khi khoá dòng `rooms`, trong một session DB riêng (lỗi chỉ log, không làm hỏng request), kể cả khi `ingest_owner` của Task vừa chết vẫn còn. Bước 5 của `CreditSweepWorker` (mỗi `interval_seconds`, mặc định 1 giờ) flush journal của mọi phòng `ACTIVE`/`PAUSED` và phòng đã kết thúc trong vòng TTL 7 ngày, nên phòng bị bỏ ACTIVE sau crash (không ai đổi trạng thái) hoặc `END_ROOM` khôi phục lỗi (Redis down) chỉ chờ tối đa một chu kỳ sweep; lỗi của một phòng chỉ log, không chặn phòng khác. Ghi song song với phiên ingest đang sống là an toàn vì claim chỉ được tính tiền một lần. Hạn chế: (1) phòng kết thúc quá 7 ngày mà journal vẫn chưa flush được thì key hết hạn; (2) rollback deploy về bản trước migration `0009` thì journal của bản mới không ai khôi phục (khoản đã trừ trên Redis vẫn còn trong ví live); (3) cơ chế dựa trên giả định các key `wallet:{hostId}:*` **không bị evict** (cấu hình giới hạn dữ liệu ElastiCache Serverless đủ lớn + cảnh báo): mất riêng một key sẽ làm journal bị ghi lại hoặc bị bỏ sót. |
| `wallet:{hostId}:journal_seq:<roomId>` | `HASH` | 7 ngày | `<sessionId>` = seq batch cuối mỗi `RoomBillingSession` đã áp vào journal, để batch gửi lại sau khi mất reply bị bỏ qua (không trừ/không cộng 2 lần); `claimed:<sessionId>` = seq cao nhất của phiên mà một claim (của bất kỳ ai) đã lấy, trả về trong reply của mỗi tick để phiên bỏ khỏi RAM các batch đã có người giữ claim. Field `<sessionId>` biến mất trong khi phiên vẫn còn batch chưa bị claim nghĩa là Redis mất dữ liệu (kể cả các marker `claimed:`): mọi batch có seq nhỏ hơn batch đầu tiên ghi sau sự cố coi như mất. Phiên đọc `usage_ledger.journal_seqs` trong PostgreSQL để bỏ các batch mà một claim tạo **trước** sự cố đã commit (claim sau sự cố chỉ chứa seq mới hơn), rồi ghi lại vào journal đúng các batch còn lại (không trừ ví lần nữa) và seed lại ví. Nếu PostgreSQL lỗi, việc sửa được giữ lại và thử lại ở batch kế tiếp (batch ghi sau sự cố không bao giờ bị ghi lại). Cửa sổ còn hở: Redis mất dữ liệu đúng lúc một Task khác đã claim nhưng **chưa commit** (vài ms); bên giữ claim vẫn commit được sau đó nên khoản đó có thể bị tính 2 lần. |
| `ai:provider:killswitch` | `HASH` | No TTL | Cờ Kill-switch của System Admin (VD `{"azure_tts:vi-VN": "TEXT_ONLY"}`) để hạ nhanh provider/ngôn ngữ gặp sự cố diện rộng sang `Text-only` không cần deploy. |

### 3.3. Thiết kế Cơ sở Dữ liệu Quan hệ trên PostgreSQL 16 (18 Bảng ACID & S3 Offload)

Cơ sở dữ liệu chính của hệ thống là **PostgreSQL 16**, kết nối bất đồng bộ qua **SQLAlchemy 2.0 Async (`asyncpg`)** và quản lý di trú lược đồ qua **Alembic** (`apps/backend/alembic/versions/0001`..`0020_promo_codes_strict_checks.py`). Hiện tại ORM (`apps/backend/app/models/`) định nghĩa **18 bảng quan hệ** (`users`, `user_profiles`, `deleted_account_records`, `plans`, `subscriptions`, `credit_packs`, `credit_ledger`, `wallets`, `wallet_promo_grants`, `payment_transactions`, `promo_codes`, `promo_redemptions`, `rooms`, `room_transcripts`, `transcript_share_links`, `usage_ledger`, `pricing_configs`, `admin_audit_logs`). Bảng `custom_vocabularies` và cột `rooms.vocabulary_id` của tính năng từ điển đã hủy (`FR-206`) đã bị xoá ở migration `0014_drop_custom_vocabulary`:

1. **Bảng `users`** (`app/models/user.py`):
   - `id`: `VARCHAR(64)` Primary Key (khớp `sub` của Amazon Cognito User Pool)
   - `email`: `VARCHAR(255)` UNIQUE NOT NULL (Indexed)
   - `role`: `VARCHAR(32)` NOT NULL DEFAULT `'HOST'` (`HOST` | `ADMIN`)
   - `status`: `VARCHAR(32)` NOT NULL DEFAULT `'ACTIVE'` (`ACTIVE` | `SUSPENDED`)
   - `created_at` / `updated_at`: `TIMESTAMPTZ`

2. **Bảng `user_profiles`** (`app/models/user.py`):
   - `id`: `UUID` Primary Key
   - `user_id`: `VARCHAR(64)` UNIQUE NOT NULL (FK $\rightarrow$ `users.id` ON DELETE CASCADE)
   - `full_name`: `VARCHAR(255)` NOT NULL
   - `avatar_url`: `VARCHAR(1024)` NULL
   - `timezone`: `VARCHAR(64)` NOT NULL DEFAULT `'Asia/Ho_Chi_Minh'`
   - `default_source_lang`: `VARCHAR(16)` NOT NULL DEFAULT `'vi-VN'`
   - `default_target_langs`: `JSON` NOT NULL DEFAULT `'["en-US"]'`
   - `company_name`: `VARCHAR(255)` NULL
   - `tax_code`: `VARCHAR(64)` NULL
   - `company_address`: `VARCHAR(512)` NULL
   - `stripe_customer_id`: `VARCHAR(128)` NULL (Indexed)
   - `preferences`: `JSON` NOT NULL DEFAULT `'{}'`
   - `created_at` / `updated_at`: `TIMESTAMPTZ`
   - *(Ghi chú mở rộng cho `EP02-S5`: sẽ bổ sung migration cột `phone_number`, `bio` khi triển khai Profile API).*

3. **Bảng `wallets`** (`app/models/wallet.py`):
   - Mỗi đợt promo (welcome bonus / promo code) được theo dõi hạn dùng độc lập trong bảng **`wallet_promo_grants`** (trừ theo thứ tự hết hạn sớm nhất FEFO; `wallets.promo_expires_at` giữ mốc hết hạn sớm nhất còn hiệu lực để sweep & gửi nhắc T-3 chính xác theo từng đợt).
   - `id`: `UUID` Primary Key
   - `host_id`: `VARCHAR(64)` UNIQUE NOT NULL (FK $\rightarrow$ `users.id` ON DELETE CASCADE)
   - `balance`: `NUMERIC(12, 4)` NOT NULL DEFAULT `0.0000` *(đơn vị **Credit**; không còn cột `currency`)*
   - `auto_degrade_tts`: `BOOLEAN` NOT NULL DEFAULT `TRUE`
   - `auto_topup_enabled`: `BOOLEAN` NOT NULL DEFAULT `FALSE`
   - `auto_topup_threshold`: `NUMERIC(12, 4)` NULL
   - `auto_topup_amount`: `NUMERIC(12, 4)` NULL
   - `default_payment_method_id`: `VARCHAR(128)` NULL
   - `version`: `BIGINT` NOT NULL DEFAULT `0` *(migration `0006_wallet_version`; mọi UPDATE qua ORM tăng `version = version + 1` ngay trong SQL. Redis live wallet dùng nó để biết snapshot seed đã gồm một thay đổi hay chưa)*
   - `created_at` / `updated_at`: `TIMESTAMPTZ`

4. **Bảng `payment_transactions`** (`app/models/wallet.py`):
   - `id`: `UUID` Primary Key
   - `host_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `users.id` ON DELETE CASCADE, Indexed)
   - `transaction_id`: `VARCHAR(128)` UNIQUE NOT NULL (Indexed — bảo đảm Idempotency cho Stripe/VietQR/Welcome Bonus)
   - `type`: `VARCHAR(32)` NOT NULL (Indexed — `TOP_UP` | `AUTO_TOP_UP` | `PROMO_CREDIT` | `USAGE_DEDUCTION` | `REFUND` | `ADMIN_ADJUSTMENT`)
   - `provider`: `VARCHAR(32)` NOT NULL (`STRIPE` | `VIETQR` | `VNPAY` | `SYSTEM` | `INTERNAL`)
   - `amount`: `NUMERIC(12, 4)` NOT NULL *(số **Credit** có dấu: cộng = nạp/tặng, trừ = sử dụng; không còn cột `currency`)*
   - `status`: `VARCHAR(32)` NOT NULL DEFAULT `'PENDING'` (Indexed — `PENDING` | `SUCCEEDED` | `FAILED`)
   - `metadata_json`: `JSON` NOT NULL DEFAULT `'{}'`
   - `created_at` / `completed_at`: `TIMESTAMPTZ`

5. **Bảng `promo_codes`** (`app/models/wallet.py` — `FR-509` / `FR-608`, mở rộng tại `0019_stripe_discount_promo_codes`, siết ràng buộc tại `0020_promo_codes_strict_checks`):
   - `id`: `UUID` Primary Key, `code` (`VARCHAR(32)` UNIQUE Indexed), `promo_type` (`VARCHAR(24)` default `'CREDIT_GRANT'`: `'CREDIT_GRANT'` | `'STRIPE_DISCOUNT'`), `credit_amount` (`NUMERIC(12, 4)` server default `0.0000`), `discount_type` (`VARCHAR(16)` NULL: `'PERCENT'` | `'AMOUNT_USD'`), `discount_value` (`NUMERIC(12, 2)` NULL), `applies_to` (`VARCHAR(16)` NULL: `'SUBSCRIPTION'` | `'TOPUP'` | `'BOTH'`), `min_amount_usd` (`NUMERIC(12, 2)` NULL), `duration` (`VARCHAR(16)` NULL: `'once'` | `'repeating'`), `duration_in_months` (`INT` NULL), `stripe_coupon_id` (`VARCHAR(128)` NULL), `stripe_promotion_code_id` (`VARCHAR(128)` UNIQUE Indexed NULL), `max_redemptions` (`INT`), `redemptions_count` (`INT` default `0`), `expires_at` (`TIMESTAMPTZ` NULL), `is_active` (`BOOL` default `TRUE`), `created_at` (`TIMESTAMPTZ`).
   - Check constraint `ck_promo_codes_type_fields`: `CREDIT_GRANT` có `credit_amount > 0`; `STRIPE_DISCOUNT` có `discount_type`, `applies_to`, `duration` khác `NULL` (CHECK coi `NULL` là đạt nên mỗi cột được chặn `IS NOT NULL` tường minh), `discount_value > 0`, `PERCENT` tối đa `100`, và `duration = 'once'` thì `duration_in_months IS NULL` còn `duration = 'repeating'` chỉ cho `applies_to = 'SUBSCRIPTION'` với `duration_in_months` từ `1` đến `12`.
   - Downgrade `0019` tắt (`is_active = FALSE`) các mã `STRIPE_DISCOUNT` trước khi xoá cột, để chúng không thành mã `CREDIT_GRANT` `0 Cr` còn dùng được.

6. **Bảng `promo_redemptions`** (`app/models/wallet.py` — `FR-509`):
   - `id`: `UUID` Primary Key, `promo_code_id` (`UUID` FK $\rightarrow$ `promo_codes.id`), `user_id` (`VARCHAR(64)` FK $\rightarrow$ `users.id`), `credit_amount` (`NUMERIC(12, 4)`), `redeemed_at` (`TIMESTAMPTZ`).
   - Ràng buộc `UNIQUE(promo_code_id, user_id)` (`uq_promo_code_user`) chống nhận trùng mã khuyến mãi.

7. ~~**Bảng `custom_vocabularies`**~~ *(Đã hủy cùng `FR-206`: bảng và cột `rooms.vocabulary_id` bị xoá ở migration `0014_drop_custom_vocabulary`).*

8. **Bảng `rooms`** (`app/models/room.py`):
   - `id`: `VARCHAR(64)` Primary Key
   - `host_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `users.id` ON DELETE CASCADE, Indexed)
   - `title`: `VARCHAR(255)` NOT NULL
   - `source_language`: `VARCHAR(16)` NOT NULL DEFAULT `'vi-VN'`
   - `target_languages`: `JSON` NOT NULL DEFAULT `'[]'`
   - `status`: `VARCHAR(32)` NOT NULL DEFAULT `'IDLE'` (Indexed — `IDLE` | `ACTIVE` | `PAUSED` | `ENDED`)
   - `host_token_hash`: `VARCHAR(128)` NOT NULL
   - `listener_passcode`: `VARCHAR(64)` NULL
   - `started_at` / `ended_at` / `created_at` / `updated_at`: `TIMESTAMPTZ`
   - *(Ghi chú mở rộng cho `EP04-S2`: sẽ bổ sung migration các cột `room_code`, `mode`, `max_listeners`, `allow_listener_download`, `total_cost`, `total_duration_sec`).*

9. **Bảng `room_transcripts`** (`app/models/room.py`):
   - `id`: `UUID` Primary Key
   - `room_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `rooms.id` ON DELETE CASCADE; **`UNIQUE`** — 1 dòng/phòng, migration `0010_transcript_export_outbox`)
   - `s3_key_master` / `s3_key_txt` / `s3_key_csv`: `VARCHAR(512)` NULL (key đầy đủ `transcripts/{roomId}/master.json`, `transcript.txt`, `transcript.csv`); `s3_key_srt` / `s3_key_vtt`: `VARCHAR(512)` NULL (**prefix** theo ngôn ngữ `transcripts/{roomId}/srt/`, `transcripts/{roomId}/vtt/`, mỗi ngôn ngữ lưu `{lang}.srt` / `{lang}.vtt`)
   - `export_status` (migration `0010`): `VARCHAR(32)` NOT NULL DEFAULT `'PENDING'` (`PENDING` | `PROCESSING` | `READY` | `FAILED` | `DELETED`) — outbox đóng gói biên bản (mục 2.5)
   - `export_attempts` (migration `0010`): `INTEGER` NOT NULL DEFAULT `0`; `next_retry_at`: `TIMESTAMPTZ` NULL; `export_error`: `VARCHAR(255)` NULL
   - `export_formats` (migration `0011`): `JSONB` NULL — snapshot `exportFormats` của gói tại thời điểm `END_ROOM`
   - `expires_at` (indexed `ix_room_transcripts_expires_at`, migration `0011`): `TIMESTAMPTZ` NULL (chốt retention theo gói lúc `END_ROOM`)
   - `summary_status` (migration `0012`): `VARCHAR(32)` NOT NULL DEFAULT `'NONE'` (`NONE` | `PROCESSING` | `READY` | `FAILED` | `DELETED`)
   - `summary_started_at` (migration `0012`): `TIMESTAMPTZ` NULL (mốc claim `PROCESSING` để reclaim sau 3 phút)
   - `summary_s3_key`: `VARCHAR(512)` NULL (key `transcripts/{roomId}/summary/{generationId}.json`)
   - `summary_cost_usd`: `NUMERIC(8, 4)` NOT NULL DEFAULT `0.0000`
   - `created_at` / `updated_at`: `TIMESTAMPTZ`

10. **Bảng `usage_ledger`** (`app/models/room.py` — Sổ cái kiểm toán chi phí theo từng giây thực tế):
    - `id`: `UUID` Primary Key
    - `room_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `rooms.id` ON DELETE CASCADE, Indexed)
    - `interval_index`: `INTEGER` NOT NULL (**`UNIQUE (room_id, interval_index)`**, migration `0007_billing_ledger_uniqueness`; flush khoá dòng `rooms` (`FOR NO KEY UPDATE`, sau khi đã khoá ví) trước khi lấy `max + 1`, nên 2 phiên cùng phòng (vd. lúc handover) không lấy trùng số)
    - `flush_token`: `VARCHAR(64)` NULL (**`UNIQUE`**, migration `0009_usage_ledger_flush_token`): token của lần claim journal Redis mà dòng này ghi xuống. Flush thử lại sau crash, hoặc 2 Task cùng ghi một claim, sẽ đụng unique index thay vì trừ Credit 2 lần. Các dòng cũ để `NULL`.
    - `journal_seqs`: `JSONB` NULL (migration `0009`): `{sessionId: seq}` = seq batch cao nhất của mỗi `RoomBillingSession` mà claim của dòng này đã giữ. Phiên phát hiện Redis mất journal đọc cột này để biết batch nào đã được tính tiền trước khi ghi lại phần còn lại. Các dòng cũ để `NULL`.
    - `start_time` / `end_time`: `TIMESTAMPTZ` NOT NULL
    - `listener_seconds`: `INTEGER` NOT NULL DEFAULT `0`
    - `peak_listeners`: `INTEGER` NOT NULL DEFAULT `0` *(migration `0015_usage_ledger_analytics`)*
    - `language_listener_seconds`: `JSONB` NOT NULL DEFAULT `'{}'::jsonb` *(migration `0015_usage_ledger_analytics` — tổng người-giây theo `preferredLang`)*
    - `audio_seconds`: `NUMERIC(8, 2)` NOT NULL
    - `stt_cost`: `NUMERIC(10, 6)` NOT NULL DEFAULT `0`
    - `mt_character_count`: `INTEGER` NOT NULL DEFAULT `0`, `mt_cost`: `NUMERIC(10, 6)` NOT NULL DEFAULT `0`
    - `tts_character_count`: `INTEGER` NOT NULL DEFAULT `0`, `tts_cost`: `NUMERIC(10, 6)` NOT NULL DEFAULT `0`
    - `fanout_event_count`: `INTEGER` NOT NULL DEFAULT `0`, `fanout_cost`: `NUMERIC(10, 6)` NOT NULL DEFAULT `0`
    - `total_cost`: `NUMERIC(10, 6)` NOT NULL
    - `created_at`: `TIMESTAMPTZ` NOT NULL

11. **Bảng `transcript_share_links`** *(Migration `0013_transcript_share_links`, `FR-409`)* (`app/models/room.py` — Link xem lại biên bản do Host tạo):
    - `id`: `UUID` Primary Key
    - `room_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `rooms.id` ON DELETE CASCADE, Indexed)
    - `created_by`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `users.id` ON DELETE CASCADE)
    - `token_hash`: `VARCHAR(64)` NOT NULL **UNIQUE** (SHA-256 hex của token; token gốc không bao giờ được lưu)
    - `token_hint`: `VARCHAR(8)` NOT NULL (4 ký tự cuối của token, chỉ để Host phân biệt các link)
    - `include_summary`: `BOOLEAN` NOT NULL DEFAULT `TRUE`; `allow_download`: `BOOLEAN` NOT NULL DEFAULT `FALSE`
    - `expires_at`: `TIMESTAMPTZ` NOT NULL (không vượt quá `room_transcripts.expires_at`)
    - `revoked_at`: `TIMESTAMPTZ` NULL
    - `last_accessed_at`: `TIMESTAMPTZ` NULL; `access_count`: `INTEGER` NOT NULL DEFAULT `0`
    - `created_at`: `TIMESTAMPTZ` NOT NULL

12. **Bảng `pricing_configs`** *(Migration `0016_admin_portal` + `0018_time_based_room_pricing`, `FR-604`/`FR-606`)* (`app/models/admin.py` — Lịch sử phiên bản đơn giá Credit, COGS tham chiếu & tỷ giá VND):
    - `id`: `UUID` Primary Key; `version`: `INTEGER` NOT NULL **UNIQUE**; `is_active`: `BOOLEAN` NOT NULL (partial unique index `WHERE is_active = true`, mặc định seed `version = 1`)
    - Đơn giá phòng theo thời gian: `base_credits_per_min` (`NUMERIC(10,4)`, mặc định `5.0000`), `extra_lang_credits_per_min` (`NUMERIC(10,4)`, mặc định `2.0000`)
    - Đơn giá thành phần legacy & COGS tham chiếu (`stt_credits_per_min`, `mt_credits_per_1k_chars`, `tts_credits_per_1k_chars`, `listener_credits_per_100_min`, `ai_summary_pro_credits`, `ai_summary_business_credits`, `*_cogs_usd_*`), `usd_to_vnd_rate` (`INTEGER`, mặc định `25500`), `effective_from`, `created_by`, `reason`, `created_at`

13. **Bảng `admin_audit_logs`** *(Migration `0016_admin_portal`, `FR-604`..`FR-609`)* (`app/models/admin.py` — Nhật ký kiểm toán quản trị **append-only**):
    - `id`: `UUID` Primary Key; `admin_id`: `VARCHAR(64)` NOT NULL (FK $\rightarrow$ `users.id` ON DELETE RESTRICT)
    - `action`, `target_type`, `target_id`, `before_json` (`JSONB` NULL), `after_json` (`JSONB` NULL), `reason` (`TEXT` NOT NULL), `ip_address` (`VARCHAR(64)` NULL), `created_at` (`TIMESTAMPTZ` NOT NULL)
    - Trigger PostgreSQL `trg_prevent_admin_audit_log_mutation` + SQLAlchemy event listener chặn mọi `UPDATE`/`DELETE`.

> **Ghi chú Migration (`0001`..`0020` đã áp dụng)**:
> - Các bảng `plans`, `subscriptions`, `credit_packs`, `credit_ledger`, `deleted_account_records`, `wallet_promo_grants`, `transcript_share_links`, `pricing_configs`, `admin_audit_logs`, cùng `0006_wallet_version`..`0020_promo_codes_strict_checks` đã được áp dụng (tổng **18 bảng**).

---

## 4. Danh mục Công nghệ & Dịch vụ AWS (Full Tech Stack)

### 4.1. Phần mềm & Ngôn ngữ Lập trình (Application Stack)
- **Frontend Service (AWS Amplify Hosting — không còn chạy trên ECS)**:
  - Framework & Ngôn ngữ: **Next.js 15 (App Router, TypeScript)** + **TailwindCSS / Shadcn UI**. Bản deploy là **static export** (`output: "export"` + `trailingSlash`, bật bằng `NEXT_OUTPUT_EXPORT=true`); `output: "standalone"` chỉ còn cho Docker local/CI. Frontend không dùng tính năng cần server (route handler, middleware, server action, `next/headers`). Các route động `/dashboard/rooms/[roomId]` (kèm trang con `/dashboard/rooms/[roomId]/history`) và `/r/[roomCode]` chỉ build 1 trang placeholder `_` (`generateStaticParams` trong `layout.tsx`) và đọc id từ URL qua `usePathname` (`lib/route-segment.ts`).
  - Triển khai bằng **AWS Amplify Hosting** dạng static, app **không nối Git** (gọi Backend qua public HTTPS `api(-dev).<domain>`). Amplify không tự build; GitHub Actions build static export rồi upload zip khi PR có label deploy. Lý do: Terraform tạo lại app bất kỳ lúc nào mà không cần GitHub token (dev bị destroy/tạo lại thường xuyên), và app deploy thủ công của Amplify chỉ phục vụ file tĩnh, không chạy SSR (đã kiểm chứng 2026-12-04).
  - Xử lý âm thanh: **WebAudio API (`AudioWorklet`)** + bộ lọc VAD (`energy-RMS VAD` kèm hangover trong `public/worklets/pcm-capture-processor.js`) để cắt khoảng lặng ngay tại trình duyệt.
  - Nhận bản dịch: Dual-mode qua `createListenerSubscriber` (`appsync-events-transport.ts` nối AWS AppSync Events khi `POST /rooms/join` trả `realtime`, tự fallback về `/ws/v1/rooms/{roomId}/subscribe` của `subtitle-subscriber.ts` ở `local`/`test` hoặc khi lỗi handshake; Host `SCR-03` giữ nguyên `/subscribe`).
- **Backend Service (`ecs-service-backend` — Docker Image riêng trên ECS Fargate)**:
  - Framework & Ngôn ngữ: **Python 3.12+ (`FastAPI` + `asyncio` + `Uvicorn` với `uvloop`)** + **Pydantic v2**.
  - Đóng gói Docker multi-stage (`python:3.12-slim`), chạy trên ECS Fargate đằng sau ALB (toàn bộ traffic của `api(-dev).<domain>`: `/api/*` và `/ws/*`), đảm nhiệm đồng thời:
    1. **REST API (`/api/v1/*`)**: Quản lý phòng, cấp Ephemeral JWT cho người nghe, xử lý Webhook thanh toán, xuất file biên bản dịch và gọi AI Summary.
    2. **Realtime Audio Ingest WebSocket (`/ws/v1/*`)**: Nhận luồng âm thanh nhị phân, ghi Redis Ring Buffer, điều phối STT -> MT -> TTS và fan-out phụ đề qua `SubtitlePublisher` (Redis Pub/Sub `room:{roomId}:subtitles` → `SubtitleRelay` mỗi Task → `RoomSubtitleHub` → `/subscribe`, bọc thêm `AppSyncFanoutSubtitlePublisher` khi bật AppSync Events để đẩy lên `/rooms/{roomId}/{channelSecret}/{lang|control}`).
    3. **Async Background Tasks (`asyncio.create_task`)**: Vòng lặp đo lường từng giây (1s Redis + 15s/Event ACID flush PostgreSQL `usage_ledger`/`credit_ledger`), đóng gói file `.txt`/`.srt`/`.vtt`/`.csv` lên S3 khi kết thúc phòng, Cron sweep hết hạn Credit/Subscription (kèm Grace Period 3 ngày) và gửi thông báo Amazon SES.
  - Thư viện bất đồng bộ (Non-blocking I/O):
    - **`sqlalchemy.ext.asyncio` + `asyncpg`**: Kết nối bất đồng bộ tới PostgreSQL 16 (Alembic migrations).
    - **`amazon-transcribe`**: SDK chính thức của AWS hỗ trợ native `asyncio` HTTP/2 bi-directional streaming.
    - **`aioboto3` / `aiobotocore`**: Gọi song song (`asyncio.gather`) tới Amazon Cognito, Amazon Translate, Amazon Polly, Amazon Bedrock và S3 mà không chặn Event Loop.
    - **`redis.asyncio`**: Đọc/ghi Redis Stream Ring Buffer (`XADD`/`XRANGE`), Rate-limit & Token Blocklist với độ trễ `< 1ms`.
- **Infrastructure as Code (IaC) & CI/CD**:
  - **Terraform (`infra/terraform/`)** tách riêng theo cloud provider (`aws/` và `azure/`), đa môi trường (`local`, `dev`, `prod`):
    - **`infra/terraform/aws/`**: Các module tái sử dụng (`vpc`, `alb`, `ecr`, `ecs`, `rds`, `elasticache`, `cognito`, `appsync`, `s3_cloudfront`, `iam`, `security`, `waf`, `dns_acm`, `amplify`, `ses`, `observability`, `dev_box_ec2`).
    - **`infra/terraform/azure/`**: Module `speech` (`azurerm_resource_group` + `azurerm_cognitive_account` kind `SpeechServices` tại `southeastasia`, `F0` cho `local`/`dev` và `S0` cho `prod`).
  - **GitHub Actions CI/CD** (`.github/workflows/backend-ci.yml`, `frontend-ci.yml`, `infra-ci.yml`, `pr-check.yml`): Tự động chạy Lint/Typecheck/Test/Terraform Validate trên mỗi PR; giai đoạn CD nằm ở `deploy.yml` (xem mục 5).

### 4.2. Dịch vụ Đám mây AWS (AWS Services Mapping)

| Nhóm chức năng | Dịch vụ AWS sử dụng | Chế độ triển khai & Tính phí |
| :--- | :--- | :--- |
| **Container Registry** | **Amazon ECR** | 1 Repository theo môi trường `voicebridgeai/<env>/backend` (FastAPI) để dev/prod có thể chung 1 AWS account; tag `IMMUTABLE` (`sha-<7>`), Lifecycle Policy giữ 10 images gần nhất. Frontend không dùng ECR. |
| **Compute (BE)** | **Amazon ECS on AWS Fargate** | Single-AZ (`ap-southeast-1a`), 1 Service `ecs-backend`: Auto-scaling `2..20 Tasks` (`1 vCPU, 2GB RAM`), kết hợp Fargate On-Demand + Fargate Spot. |
| **Compute (FE)** | **AWS Amplify Hosting** | Next.js 15 static export (`platform = WEB`, framework `Next.js - SSG`, không nối Git, không cần GitHub token); tính phí theo mức dùng (không có phí idle). Quản lý bằng Terraform module `amplify` (app `voicebridgeai-<env>-web`, branch `main`, auto-build tắt, env `NEXT_PUBLIC_API_URL=https://api(-dev).<root>`, `NEXT_PUBLIC_STRIPE_PUBLISHABLE_KEY` nếu có, `NEXT_PUBLIC_SUPPORT_EMAIL=support@dev.<root>` (dev) / `support@<root>` (prod) nếu có `root_domain`, `NEXT_PUBLIC_SITE_URL=https://dev.<root>` / `https://<root>` khi có `custom_domain` (làm `metadataBase` cho URL Open Graph/canonical tuyệt đối; không có custom domain thì job `deploy-frontend` tự fallback sang `https://<branch>.<defaultDomain>` của Amplify kèm warning, vì thiếu biến này Next.js sẽ ghi `http://localhost:3000`; ảnh `/opengraph-image` xuất ra không có đuôi file nên module đặt custom header `Content-Type: image/png` cho đường dẫn này); CI đọc các biến `NEXT_PUBLIC_*` này từ app lúc build). Rewrite rule theo thứ tự: `/dashboard/rooms/<id>/history`, `/dashboard/rooms/<id>` và `/r/<id>` (kèm `/` và `/index.txt`) → trang placeholder `_` (`200`), còn lại `/<*>` → `/404.html` (`404-200`). Domain (`aws_amplify_domain_association`, cert `AMPLIFY_MANAGED`, Amplify tự tạo record Route 53): `dev.<root>` (dev), `<root>` + `www.<root>` (prod). |
| **Load Balancing** | **AWS Application Load Balancer (ALB)** | 1 ALB chỉ phục vụ Backend: HTTPS:443 (ACM) chỉ forward path allow-list `/api/*` và `/ws/*` (listener rule priority 10) về Target Group `ecs-backend` (bật WebSocket & Deregistration Delay 120s); mọi path khác (bot quét `/wp-content`, `/.env`, `/actuator`, `/docs`, ...) nhận `404` JSON `{"error":{"code":"NOT_FOUND"}}` ngay tại ALB (default action `fixed-response`) nên không tới container. HTTP:80 redirect 301 sang HTTPS. Backend nhận env `FORWARDED_ALLOW_IPS` = VPC CIDR để Uvicorn (proxy headers bật mặc định) tin `X-Forwarded-For`/`-Proto` từ ALB, nên access log ghi IP thật của client. |
| **DNS & TLS** | **Amazon Route 53** + **AWS ACM** | Hosted Zone có sẵn (`var.root_domain`). Module `dns_acm` tạo 2 certificate DNS-validated: `ap-southeast-1` cho ALB, `us-east-1` cho CloudFront. Alias `A`/`AAAA`: ALB -> `api-dev.<root>` / `api.<root>`; CloudFront -> `cdn-dev.<root>` / `cdn.<root>`. Frontend Amplify: `dev.<root>` / `<root>`. |
| **Realtime Fan-out** | **AWS AppSync Events** *(Dual-mode `dev`/`prod`; fallback `/subscribe` + Redis Pub/Sub)* | Serverless Pub/Sub WebSocket (`AWS::AppSync::Api` + `ChannelNamespace rooms`, per-room 128-bit `channelSecret`): `PublishAuthModes = AWS_IAM` (Backend ký SigV4 + quyền `appsync:EventPublish`), `SubscribeAuthModes = API_KEY` (subscribe-only cho Listener); tính phí thuần túy theo số triệu bản tin và số phút kết nối. |
| **Media CDN & Storage** | **Amazon S3** + **Amazon CloudFront** | - **TTS Audio Chunks (`.mp3`)**: S3 Lifecycle tự động xóa sau **24 giờ**, phân phối qua CloudFront Edge Cache.<br>- **Compiled Transcripts (`.txt`, `.srt`, `.vtt`, `.csv`, `.json`)**: Đóng gói lên S3 bởi `transcript_export_worker` sau khi kết thúc phòng (mục 2.5), hết hạn theo `room_transcripts.expires_at` của gói (`7/30/90/365 ngày`), S3 Lifecycle `380 ngày` làm lưới an toàn, tải xuống qua S3 Pre-signed URL. |
| **In-Memory State** | **Amazon ElastiCache for Valkey 8 Serverless** | Cluster Mode, Multi-AZ HA; dùng Cluster hash tags (`room:{roomId}:*`, `wallet:{hostId}:*`) để các thao tác Lua/pipeline nhiều key nằm cùng một slot. |
| **Speech-to-Text (STT)** | **Amazon Transcribe Streaming** | HTTP/2 Streaming API, tính phí theo giây âm thanh thực tế. |
| **Machine Translation (MT)** | **Amazon Translate** | Real-time Text Translation API, tính phí theo số ký tự dịch. |
| **Text-to-Speech (TTS)** | **Amazon Polly Neural** *(Primary)* + **Azure AI Speech Neural (`southeastasia`)** *(cho `vi-VN`, `th-TH`, `id-ID`)* | Bọc qua `TTSProviderAdapter` (`app/integrations/tts.py`); gọi Azure REST `cognitiveservices/v1` qua `httpx.AsyncClient` (không cài C++ SDK, đồng vùng Singapore `< 5ms`). Dùng gói **`F0` Free** (500k ký tự/tháng) cho `local`/`dev`, và gói **`S0` Standard** (`$16/1M ký tự`, commercial-use, high concurrency) cho `prod`. Voice `vi-VN`: `vi-VN-HoaiMyNeural` (Nữ) / `vi-VN-NamMinhNeural` (Nam). Key lưu trên AWS Secrets Manager (`AZURE_SPEECH_KEY`, `AZURE_SPEECH_REGION`); tự fallback `Text-only` (`0 Cr`) khi timeout/`5xx` hoặc chưa cấu hình key. |
| **Email Notifications** | **Amazon SES** | Nội dung email render từ template **Jinja2** `app/templates/email/*.html.j2` (layout chung `base.html.j2`, HTML table + inline CSS tương thích Gmail/Outlook, autoescape, kèm bản plain-text); `PAYMENT_SUCCEEDED` chọn template theo `purchaseType` (`PLAN` nâng gói, `TOPUP` mua credit, `AUTO_TOPUP`), link CTA dựa trên `FRONTEND_BASE_URL`. Gửi OTP Cognito và 7 loại thông báo nghiệp vụ (Hóa đơn PDF, Nhắc gia hạn VietQR T-7/T-3/T-1, `PAST_DUE`, Promo sắp hết hạn, Biên bản sẵn sàng). Terraform module `ses`: mỗi env xác thực domain identity riêng (`dev.<root>` cho dev, `<root>` cho prod) để dùng chung 1 AWS account; Easy DKIM (3 CNAME Route 53, RSA 2048), custom MAIL FROM `mail.<mail_domain>` (MX + SPF `include:amazonses.com`), DMARC `_dmarc.<mail_domain>` (`p=none` mặc định). Sender `no-reply@<mail_domain>` được inject vào ECS qua env `SES_SENDER_EMAIL`; task role chỉ được `ses:SendEmail`/`ses:SendRawEmail` với điều kiện `ses:FromAddress` = sender (resource `identity/*` vì ở sandbox SES còn kiểm tra quyền trên identity người nhận). Khi account còn ở SES sandbox, người nhận phải là identity đã xác minh (`ses_sandbox_recipient_emails` trong `terraform.tfvars` gitignored); account-level suppression list bật cho `BOUNCE` + `COMPLAINT`. |
| **AI Meeting Summary (LLM)** | **Amazon Bedrock** (`global.anthropic.claude-haiku-4-5-20251001-v1:0` / `apac.amazon.nova-lite-v1:0`) | Bọc qua `app/integrations/bedrock.py` (Converse API + forced tool use `record_summary`, cấu hình qua `BEDROCK_MODEL_ID` / `BEDROCK_REGION`). Gọi đồng bộ khi Host bấm *"Tóm tắt AI"*, tính phí theo Input/Output Tokens và lưu cache trong prefix `transcripts/{roomId}/summary/{generationId}.json` theo hạn `room_transcripts.expires_at` (S3 Lifecycle `365 ngày` làm lưới an toàn). |
| **Primary Relational DB** | **Amazon RDS for PostgreSQL 16** (Local: PostgreSQL 16 Docker / DevBox) | Cơ sở dữ liệu quan hệ ACID chính (18 bảng), kết nối qua `asyncpg` & SQLAlchemy 2.0, migration qua Alembic (`0001`..`0020`). |
| **Authentication** | **Amazon Cognito** | Quản lý tài khoản Host; Backend FastAPI trực tiếp xác thực Cognito JWT và cấp Ephemeral JWT cho người nghe. |
| **Monitoring & Tracing** | **Amazon CloudWatch** (EMF + Dashboard + SNS Alarms) | Thu thập Container Logs (`/ecs/...`), CloudWatch Embedded Metric Format (`VoiceBridgeAI`: `SttLatencyMs`, `MtLatencyMs`, `TtsLatencyMs`, `EndToEndLatencyMs`, `ActiveRoomsCount`, `TotalListenersCount`, `BillingDeductionErrorsCount`), Dashboard vận hành và Alarm `EndToEndLatencyMs P95 > 1500ms` (3 phút) / `BillingDeductionErrorsCount >= 1` qua SNS. |

---

## 5. Thiết kế Quy trình CI/CD, Đóng gói Docker Backend & Triển khai ECS/Amplify (CI/CD & Deployment Architecture)

### 5.1. Kiến trúc Luồng CI/CD với GitHub Actions, Amazon ECR, ECS Fargate & AWS Amplify

```mermaid
flowchart LR
    subgraph GitHub["GitHub Repository (Monorepo)"]
        Push["Merge PR vào main\n(có label deploy:dev / deploy:prod)\nhoặc workflow_dispatch"]
        GHA["GitHub Actions Runner\n(Path Filter: apps/web vs apps/backend)"]
    end

    subgraph CI_Pipeline["Giai đoạn CI (Test & Build Docker)"]
        TestFE["Job 1a: Frontend CI\n- pnpm lint & typecheck\n- vitest unit tests\n- pnpm build"]
        TestBE["Job 1b: Backend CI\n- ruff lint & mypy\n- pytest-asyncio\n- Docker build (Python 3.12 + uvloop)"]
    end

    subgraph AWS_Cloud["AWS Cloud (OIDC Auth - Không dùng Static Keys)"]
        ECR_BE[("Amazon ECR\nrepo: voicebridgeai/<env>/backend (IMMUTABLE)\ntag: sha-<7 ký tự>")]
        Amplify_FE["AWS Amplify Hosting\nstatic, không nối Git\nupload zip"]
        ECS_BE["ECS Fargate Service: backend\nZero-Downtime Rolling Deploy\n+ SIGTERM Handover (120s)"]
    end

    Push --> GHA
    GHA -->|"Thay đổi trong apps/web/**"| TestFE
    GHA -->|"Thay đổi trong apps/backend/**"| TestBE
    TestFE -->|"static export + create/start-deployment"| Amplify_FE
    TestBE -->|"Push Image"| ECR_BE
    ECR_BE -->|"Update Task Definition"| ECS_BE
```

### 5.2. Thiết kế Đóng gói Docker cho BE (`backend`) và Build FE

1. **Frontend (`apps/web` — Next.js 15, CI build static export và host trên AWS Amplify; Dockerfile chỉ còn dùng cho kiểm tra local/CI)**:
   - **Stage 1 (`deps`)**: Dùng `node:20-alpine`, cài đặt dependencies qua `pnpm install --frozen-lockfile`.
   - **Stage 2 (`builder`)**: Chạy `pnpm build` với cấu hình `output: "standalone"` trong `next.config.ts` để tách riêng thư mục `.next/standalone` siêu nhẹ (loại bỏ toàn bộ `devDependencies`).
   - **Stage 3 (`runner`)**: Dùng `node:20-alpine` chạy dưới quyền user `nextjs` (non-root), copy `.next/standalone` và `.next/static`, mở cổng `3000`, khởi chạy bằng `node server.js` (Kích thước image chỉ `~120MB`, thời gian khởi động container `< 2 giây`).
   - **Healthcheck**: `GET /api/health` trả về `200 OK`.

2. **Backend Dockerfile (`apps/backend/Dockerfile` — Python 3.12 FastAPI + `uvloop`)**:
   - **Stage 1 (`builder`)**: Dùng `python:3.12-slim` kết hợp trình quản lý gói tốc độ cao **`uv`** (`ghcr.io/astral-sh/uv`), biên dịch toàn bộ thư viện (`fastapi`, `uvicorn[standard]`, `uvloop`, `amazon-transcribe`, `aioboto3`, `redis`) vào môi trường ảo `/opt/venv`.
   - **Stage 2 (`runner`)**: Dùng `python:3.12-slim`, cài đặt `libopus0` / `ffmpeg` (phục vụ xử lý frame âm thanh Opus/PCM), chạy dưới quyền user `appuser` (non-root), mở cổng `8000`.
   - **Entrypoint**: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --loop uvloop --http httptools --ws websockets-sansio --timeout-graceful-shutdown 120`.
   - **Healthcheck**: `GET /api/v1/health` kiểm tra sâu PostgreSQL (`SELECT 1`) + Redis (`PING`) kèm `latenciesMs` (`200 OK` khi khỏe, `503` khi `degraded` hoặc `draining`).

### 5.3. Quy trình Chi tiết trên GitHub Actions (`.github/workflows/`)

Pipeline được tách thành các workflow chuyên biệt theo **Path Filtering** (chỉ chạy job cho phần có thay đổi code):

1. **Giai đoạn 1 — Kiểm tra Chất lượng Code & Unit Test (Đã triển khai trên mọi Pull Request và Push)**:
   - **`frontend-ci.yml`** (`apps/web/**`): `pnpm lint` (ESLint) + `pnpm typecheck` (`tsc --noEmit`) + `pnpm test:run` (Vitest) + `pnpm build`.
   - **`backend-ci.yml`** (`apps/backend/**`): `uv run ruff check .` (Lint) + `uv run mypy app` (Typecheck) + `uv run pytest -v` (Unit & Async Integration Tests với `fakeredis` + SQLite/PostgreSQL async + mock AWS clients).
   - **`infra-ci.yml`** (`infra/terraform/**`): `terraform fmt -check -recursive` + `terraform validate` cho cả 6 stacks (`aws/{local,dev,prod}` và `azure/{local,dev,prod}`).
   - **`pr-check.yml`**: Kiểm tra tiêu chuẩn PR/Commit.

2. **Giai đoạn 2 — CD gắn nhãn PR (`deploy.yml`, đã triển khai)**: Việc merge vào `main` **không tự deploy**. Chỉ khi PR có label `deploy:dev` và/hoặc `deploy:prod` và được **merge vào `main`** (hoặc chạy tay qua `workflow_dispatch` với `environment`/`target`/`ref`), workflow mới chạy:
   - Job `resolve-deploy-plan` đọc label, lấy `merge_commit_sha`, tính image tag bất biến `sha-<7 ký tự>` và lọc theo file thay đổi (`apps/backend/**` -> deploy Backend; `apps/web/**` -> deploy Frontend). Nếu PR có label nhưng không đổi `apps/**`, job ghi cảnh báo "nothing to deploy" vào Step Summary (thay đổi `infra/` được apply qua `make deploy-dev|prod`).
   - Với `workflow_dispatch`: `ref` phải đã nằm trên `main` (kiểm tra qua `compare/<sha>...main`) và mọi run `Backend CI`/`Frontend CI`/`Infrastructure CI` của commit đó phải `success`/`skipped`, nếu không workflow dừng. Với đường PR, required status checks do branch protection của `main` đảm bảo trước khi merge.
   - Toàn bộ CD nằm trong một file `deploy.yml`: job `deploy-backend` và `deploy-frontend` chạy `matrix.environment` lấy từ output `environments` (`["dev"]`, `["prod"]` hoặc `["dev","prod"]`) với `max-parallel: 1` + `fail-fast: true`, nên dev chạy trước và nếu dev lỗi thì leg prod bị hủy; GitHub Environment `prod` phải bật **Required reviewers**.
   - Xác thực AWS bằng `aws-actions/configure-aws-credentials` (pin SHA 40 ký tự) qua **IAM OIDC**, role `voicebridgeai-<env>-github-deploy-role` (secret `AWS_DEPLOY_ROLE_ARN` theo GitHub Environment `dev`/`prod`, trust policy khóa theo `environment:<env>`; claim `sub` chứa tên repo, dạng `repo:vuthehuyht@31652864/voicebridge-ai@1451607004:environment:<env>` vì repo bật immutable subject, nên mỗi lần đổi tên repo phải cập nhật trust policy của role, hiện được quản lý ngoài Terraform). Không dùng static key và không dùng tag `latest`.
   - **Backend**: build `apps/backend` -> push `voicebridgeai/<env>/backend:sha-<7>` lên ECR (bỏ qua build nếu tag đã tồn tại) -> đăng ký Task Definition mới từ revision **mới nhất** của family (chỉ đổi image container `backend`, giữ env/secret do Terraform cập nhật) -> chạy one-off ECS task `alembic upgrade head` trong VPC (network config lấy từ service; dừng nếu `exitCode != 0`) -> `update-service --force-new-deployment` -> `aws ecs wait services-stable` -> xác nhận deployment `PRIMARY` dùng đúng revision mới và `rolloutState = COMPLETED` (phát hiện circuit breaker rollback).
   - Terraform `aws_ecs_service.backend` đặt `lifecycle.ignore_changes = [task_definition]`: CI là nơi duy nhất rollout image; `terraform apply` không kéo service về `var.backend_image_tag`. Thay đổi env/secret trong Terraform sẽ có hiệu lực ở lần chạy `deploy.yml` kế tiếp.
   - IAM deploy role cần tối thiểu: `ecr:GetAuthorizationToken`, `ecr:BatchCheckLayerAvailability`, `ecr:InitiateLayerUpload`, `ecr:UploadLayerPart`, `ecr:CompleteLayerUpload`, `ecr:PutImage`, `ecr:DescribeImages`, `ecs:DescribeServices`, `ecs:DescribeTaskDefinition`, `ecs:RegisterTaskDefinition`, `ecs:RunTask`, `ecs:DescribeTasks`, `ecs:UpdateService`, `iam:PassRole` (execution + backend task role), `amplify:ListApps`, `amplify:CreateDeployment`, `amplify:StartDeployment`, `amplify:GetJob`.
   - **Frontend**: tìm app theo tên `voicebridgeai-<env>-web` bằng `aws amplify list-apps` (đổi được qua biến `AMPLIFY_APP_NAME`; không lưu app id vì id đổi mỗi lần tạo lại app) và lấy các biến `NEXT_PUBLIC_*` từ app -> `pnpm build` với `NEXT_OUTPUT_EXPORT=true` -> nén `apps/web/out` -> `create-deployment` -> PUT zip lên `zipUploadUrl` -> `start-deployment` (branch `AMPLIFY_BRANCH_NAME`, mặc định `main`) -> poll `get-job` đến `SUCCEED`. App không nối Git nên Amplify không bao giờ tự build.

3. **Giai đoạn 3 — Triển khai Không Gián Đoạn lên Amazon ECS Fargate (Zero-Downtime Rolling Deploy cho Backend)**:
   - Service `ecs-backend` dùng `deploymentConfiguration`: `minimumHealthyPercent = 100%`, `maximumPercent = 200%` (ECS khởi tạo container mới, đợi vượt qua ALB Healthcheck rồi mới gửi `SIGTERM` cho container cũ).
   - Khi container cũ nhận `SIGTERM`, cơ chế **Make-Before-Break Handover (`FR-602`)** kích hoạt trong `stopTimeout = 120s`, chuyển các phòng đang nói sang container mới với **0ms gián đoạn**.
   - **Tự động Rollback (ECS Deployment Circuit Breaker)**: `deploymentCircuitBreaker (enable=true, rollback=true)`; nếu container mới lỗi healthcheck liên tiếp, ECS hủy đợt deploy và quay về bản trước.

### 5.4. Triển khai Hạ tầng bằng Makefile (Terraform)
- `make deploy-dev` / `make deploy-prod`: apply Azure AI Speech (`F0` cho dev, `S0` cho prod) trước, đọc output `speech_primary_key`/`speech_region`/`speech_endpoint` rồi truyền sang Terraform AWS qua `TF_VAR_azure_speech_*`. Key được Makefile ghi bằng `aws secretsmanager put-secret-value` vào secret riêng `voicebridgeai-<env>-azure-speech-key` (ngoài Terraform nên KHÔNG nằm trong AWS state; Terraform chỉ đọc metadata qua `data.aws_secretsmanager_secret` và truyền `TF_VAR_azure_speech_secret_name`), ECS inject vào backend dưới dạng `AZURE_SPEECH_KEY`, cùng env `AZURE_SPEECH_REGION`/`AZURE_SPEECH_ENDPOINT`. `make destroy-<env>` xoá luôn secret này.
- **Backend task role (`voicebridgeai-<env>-ecs-backend-task-role`)**: ngoài Transcribe/Translate/Polly/Bedrock/S3/AppSync, được cấp `cognito-idp:AdminGetUser` + `cognito-idp:AdminUserGlobalSignOut` giới hạn trên đúng user pool của env (`module.cognito.user_pool_arn`). Các API Cognito công khai (`SignUp`, `InitiateAuth`, `ChangePassword`, `ForgotPassword`, ...) xác thực bằng client ID/access token nên không cần IAM. Khi thêm lời gọi `admin_*` mới trong `app/integrations/cognito.py` phải bổ sung action tương ứng vào `modules/iam`.
- **Runtime secrets (1 secret JSON / env)**: Secrets Manager tính phí $0.40/secret/tháng nên toàn bộ secret runtime của backend nằm trong **một** secret `voicebridgeai-<env>-app-secrets` (JSON keys: `DATABASE_URL`, `JWT_SECRET_KEY`, `EMAIL_HASH_PEPPER`; tùy chọn — chỉ thêm khi biến Terraform có giá trị: `AZURE_SPEECH_KEY`, `STRIPE_SECRET_KEY` (`TF_VAR_stripe_secret_key`), `STRIPE_WEBHOOK_SECRET` (`TF_VAR_stripe_webhook_secret`, endpoint `https://api(-dev).<root>/api/v1/webhooks/payment/stripe`)). Task definition dùng `valueFrom = "<arn>:<KEY>::"`, ECS agent lấy giá trị khi task khởi động và inject thành env cùng tên (app chỉ đọc `os.environ`, task role không cần quyền Secrets Manager). Execution role chỉ được `GetSecretValue` trên ARN này (prod: kèm `kms:Decrypt` KMS key riêng). Cấu hình không bí mật (`REDIS_URL`, `COGNITO_*`, `CORS_ORIGINS`, `FRONTEND_BASE_URL` = origin Amplify dùng cho success/cancel URL của Stripe Checkout, ...) để ở env thường. Backend chỉ dùng `MockStripeClient` khi `ENV=local|test`; ở `dev|staging|production` thiếu `STRIPE_SECRET_KEY` thì mọi endpoint thanh toán trả `503 SERVICE_UNAVAILABLE` ("Payment provider is not configured") thay vì trả link checkout giả. `user_profiles.stripe_customer_id` đã lưu được xác minh bằng `GET /v1/customers/{id}` trước mỗi checkout/SetupIntent; nếu Stripe trả `404 resource_missing` hoặc `deleted: true` (ID tạo bởi mock, sandbox/account khác, hoặc bị xóa trên Dashboard) thì backend tạo Customer mới và ghi đè. Thêm secret mới = thêm key vào `local.app_secrets` + `local.app_secret_keys` rồi chạy `deploy.yml` (Terraform bỏ qua `task_definition` của service). `make destroy-dev|prod` xóa AWS trước, Azure sau. Cách làm này giống `make deploy-local`.
- Đặt `root_domain` (ví dụ `voicesbridgeai.shop`) trong `terraform.tfvars` để bật `module.dns_acm`, Route 53 Alias, HTTPS cho ALB/CloudFront và tự cấu hình CORS/Cognito callback theo domain Amplify.
