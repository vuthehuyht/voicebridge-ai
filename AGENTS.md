# AGENTS.md

> Core architectural context and strict engineering guardrails for AI coding agents working on the **Realtime Speech-to-Speech & Speech-to-Text Translation System**. Keep this file concise; consult the specific specification files below via progressive disclosure.

## 1. Progressive Disclosure (Specification Routing)

DO NOT read all specification files at once. Read ONLY the document relevant to your current task:

| When working on... | MUST read specification |
| :--- | :--- |
| Feature Epics & Sub-Epics Breakdown (`EPIC-01` .. `EPIC-09`, `EP01-S1` .. `EP09-S6`) & Current Status | [epics-and-sub-epics.md](docs/tasks/epics-and-sub-epics.md) |
| Implementation Roadmap, 10 Execution Phases & Granular Task Breakdown (`TASK-AUTH-01` .. `TASK-UI-13`) | [implementation-tasks-roadmap.md](docs/tasks/implementation-tasks-roadmap.md) |
| 4 Fixed Plans, 3-Bucket Credit Wallet (`1 USD = 100 Cr`), Per-Second Billing, Entitlements, Stripe/VietQR, Host/Listener permissions | [01-business-requirements-and-billing.md](docs/specs/01-business-requirements-and-billing.md) |
| Detailed business logic & Acceptance Criteria for all 48 features (`FR-101` .. `FR-609`, incl. Admin Portal & `FR-409` transcript share links) | [02-functional-specifications.md](docs/specs/02-functional-specifications.md) |
| AWS Single-AZ architecture, Redis keys, 18 PostgreSQL tables, Failover/Handover, Terraform & GitHub Actions CI/CD | [03-system-architecture-and-techstack.md](docs/specs/03-system-architecture-and-techstack.md) |
| Monorepo structure, REST API (`/api/v1/*`), WebSocket JSON payloads, S3 schemas (`master.json`, `summary.json`), 7 UI screens | [04-api-websocket-and-ui-specs.md](docs/specs/04-api-websocket-and-ui-specs.md) |

---

## 2. Tech Stack & Core Architecture

- **Frontend (`apps/web`)**: Next.js 15 (App Router, TypeScript, `output: "export"` for Amplify, `"standalone"` for Docker), TailwindCSS, Shadcn UI, WebAudio (`AudioWorklet` + energy-RMS VAD with hangover), dual-mode listener subtitles (`AppSyncEventsTransport` over AWS AppSync Events in `dev`/`prod` with automatic fallback to `/ws/v1/rooms/{roomId}/subscribe`; Host Studio keeps `/subscribe`).
- **Backend (`apps/backend`)**: Python 3.12+, **FastAPI**, **Uvicorn (`uvloop` + `httptools`)**, **Pydantic v2**, package management via **`uv`**. Consolidates REST API (`/api/v1/*`), WebSocket Audio Ingest (`/ws/v1/*`), and Async Background Workers in a single unified service.
- **Database & State**:
  - **PostgreSQL 16 (Primary ACID Database)**: 18 relational tables (`users`, `user_profiles`, `deleted_account_records`, `plans`, `subscriptions`, `credit_packs`, `credit_ledger`, `wallets`, `wallet_promo_grants`, `payment_transactions`, `promo_codes`, `promo_redemptions`, `rooms`, `room_transcripts` [metadata & S3 keys], `transcript_share_links`, `usage_ledger`, `pricing_configs`, `admin_audit_logs`). Handled via **SQLAlchemy 2.0 Async (`asyncpg`)** and **Alembic** migrations (`0001`..`0020`). The custom vocabulary feature (`FR-206`) was removed; migration `0014` dropped its table, `rooms.vocabulary_id` and the plan entitlements.
  - **ElastiCache for Valkey 8 Serverless (Cluster Mode, Multi-AZ HA)**: 10s Audio Ring Buffer (`STREAM`), active TTS listener counter (`tts_count`), durable session `TranscriptLog` (`ZSET room:{roomId}:transcript_log`, dual-writing legacy `live_transcripts` List during transition), per-room subtitle Pub/Sub channel (`room:{roomId}:subtitles`). All room (`room:{roomId}:*`) and wallet (`wallet:{hostId}:*`) keys use Cluster hash tags so multi-key Lua/pipeline operations share one slot.
  - **Amazon S3**: Permanent transcript package storage (`master.json`, `.txt`, `.md`, `.srt`, `.vtt`, `.csv`), AI summaries (`summary.json`), and 24h TTS audio chunks (`.mp3`), served via CloudFront (`PriceClass_200`) and accessed from private ECS tasks via an S3 Gateway VPC Endpoint (`$0`).
- **AWS AI & Fan-out Pipeline**: Amazon Transcribe Streaming (STT) -> Amazon Translate (MT) -> Multi-Provider Neural TTS (Amazon Polly primary + Azure AI Speech Neural `southeastasia` via `httpx.AsyncClient` for `vi-VN`, `th-TH`, `id-ID`) -> S3/CloudFront + unified `SubtitlePublisher` (`RedisSubtitlePublisher` -> `SubtitleRelay` -> `RoomSubtitleHub` `/subscribe`, wrapped by `AppSyncFanoutSubtitlePublisher` in `dev`/`prod` to push to AWS AppSync Events `/rooms/{roomId}/{channelSecret}/lang/{lang}` and `/control` for 1,000+ listeners/room; `local`/`test` deliver in-process). On-demand meeting summaries use **Amazon Bedrock** (`global.anthropic.claude-haiku-4-5-20251001-v1:0` / `apac.amazon.nova-lite-v1:0`).
- **Deployment**: Frontend is hosted on **AWS Amplify Hosting** as a **static export** (`platform = WEB`, Terraform module `amplify`; the app is not connected to Git, so no GitHub token is needed and Amplify never builds on its own; CI builds `apps/web/out` with `NEXT_OUTPUT_EXPORT=true`, finds the app by name `voicebridgeai-<env>-web`, and uploads it via `aws amplify create-deployment`/`start-deployment`; dynamic routes are rewritten to a `_` placeholder page, so never add server-only Next.js features). Backend: GitHub Actions (`ubuntu-24.04-arm`, AWS OIDC) -> build ARM64 `backend` Docker image -> push to **Amazon ECR** -> rolling deploy to the **Amazon ECS Fargate** (`ARM64` Graviton, `FARGATE_SPOT` in `dev`, On-Demand `FARGATE` in `prod`) backend service behind an ALB (`idle_timeout = 300s`) in `ap-southeast-1a`. Deploys are **label-gated**: only a PR merged into `main` carrying label `deploy:dev` and/or `deploy:prod` (or a manual `workflow_dispatch`) runs `.github/workflows/deploy.yml` (`deploy-backend` / `deploy-frontend` jobs with an env matrix, dev before prod; backend runs `alembic upgrade head` as a one-off ECS task before rollout; Terraform ignores the ECS service `task_definition` so CI owns image rollouts). Transactional email via **Amazon SES** (Terraform module `ses`: per-env domain identity `dev.<domain>`/`<domain>` with DKIM + custom MAIL FROM + DMARC; sender injected as `SES_SENDER_EMAIL`). DNS/TLS via Route 53 + ACM (`api(-dev).<domain>` -> ALB, `cdn(-dev).<domain>` -> CloudFront, `dev.<domain>`/`<domain>` -> Amplify). `make deploy-dev|prod` applies Azure AI Speech first, then AWS (same as `deploy-local`).

---

## 3. Monorepo Layout

```text
voicebridgeai/
├── .github/workflows/deploy.yml      # CD: label-gated (deploy:dev / deploy:prod) -> backend ECR/ECS + frontend Amplify
├── apps/
│   ├── web/                          # Next.js 15 (hosted on AWS Amplify Hosting)
│   │   ├── src/app/                  # UI Screens SCR-01..SCR-07
│   │   ├── public/worklets/          # AudioWorklet runtime JS: PCM 16kHz resampler (anti-aliased) + RMS VAD (tests in src/worklets/)
│   │   └── src/lib/                  # API Clients, Subtitle Subscriber (/subscribe WS), AppSync Events Transport + Listener Subscriber (dual-mode), Audio Ingest Client (ring buffer), Adaptive Audio Queue, errors/ (VI/EN), i18n/ (vi/en)
│   └── backend/                      # FastAPI + asyncio/uvloop Docker (Port 8000)
│       ├── alembic/                  # Database schema migrations (asyncpg)
│       ├── app/
│       │   ├── main.py               # Entrypoint (/api/v1, /ws/v1, Lifespan background tasks)
│       │   ├── api/                  # Routes (admin, auth, users, rooms, plans, subscriptions, wallets, webhooks, share_links, health) & deps.py
│       │   ├── core/                 # config.py, db.py (async engine), lifecycle.py (DrainCoordinator SIGTERM handover), logging_config.py, metrics.py (CloudWatch EMF), security.py, exceptions/ (domain exception package)
│       │   ├── models/               # SQLAlchemy 2.0 ORM Models (18 PostgreSQL tables)
│       │   ├── repositories/         # Async data access (base, admin_*, user, plan, wallet, room, share_link)
│       │   ├── schemas/              # Pydantic v2 Models & Binary Audio protocol
│       │   ├── services/             # Business Logic (auth, rooms, billing, transcripts, email rendering)
│       │   ├── templates/email/      # Jinja2 transactional email templates (base.html.j2 + 1 file per event)
│       │   ├── assets/fonts/         # Be Vietnam Pro TTF (SIL OFL) for Unicode/Vietnamese customer names in English PDF receipts
│       │   ├── utils/                # Pure helpers with no business logic or I/O (time, credits, billing_display)
│       │   ├── integrations/         # AWS Clients (Cognito, S3, Transcribe, Translate, Polly, Bedrock, AppSync)
│       │   ├── ws/                   # v1/ WS routers (ingest, subscribe) like api/v1; handshake, Binary Audio Ingest, 500ms ACK, BackfillSession (FLAG_BACKFILL) bounded by persisted offline gaps (backfill_gaps, capped at pausedAtMs), speaker presence (ingest_online + per-task SpeakerStatusWatcher -> SPEAKER_STATUS), afterSeq catch-up & RESYNC, subtitle hub + Redis Pub/Sub subtitle bus, SIGTERM DrainCoordinator & PREPARE_HANDOVER (EP09-S1)
│       │   └── workers/              # Asyncio tasks: Per-Second Credit Billing, Cron Sweep, Transcript Export Worker (S3), Speaker Offline auto-PAUSE (15 min), CloudWatch EMF Metrics Reporter
│       └── tests/                    # pytest + pytest-asyncio + mocks
├── infra/terraform/                  # Terraform stacks: aws/environments/{local,dev,prod} + Azure AI Speech
└── Makefile                          # install, lint, test, dev-fe/dev-be, db-migrate, deploy-local|dev|prod
```

---

## 4. Strict Engineering Guardrails

### 4.1. Async I/O & Concurrency in FastAPI
- **NO Blocking I/O inside `async def`**: Never use synchronous `boto3`, `requests`, `time.sleep()`, or synchronous `redis.Redis` inside the event loop.
- **Required Async Libraries**:
  - Database: `sqlalchemy.ext.asyncio` + `asyncpg`.
  - STT: `amazon-transcribe` (native `asyncio` HTTP/2 streaming).
  - AWS Services (S3, Translate, Polly, Bedrock, Cognito, AppSync): `aioboto3` / `aiobotocore`.
  - Redis: `redis.asyncio`.
  - External HTTP: `httpx.AsyncClient`.
- **Parallel N-Language Translation (`FR-304`)**: Always use `await asyncio.gather(*tasks)` when translating a segment into $N$ target languages to keep total MT latency `< 150ms`.

### 4.2. Byte-Level Binary Protocol & Zero-Downtime Failover
- **16-byte Binary Audio Header (Big-Endian `>IQBBH`)**:
  - Python unpack/pack: `seq_id, timestamp_ms, codec, flags, _ = struct.unpack(">IQBBH", frame[:16])` (4 + 8 + 1 + 1 + 2 = 16 bytes), followed by `audio_payload = frame[16:]`.
  - TypeScript `DataView`: `getUint32(0, false)`, `getBigUint64(4, false)`, `getUint8(12)`, `getUint8(13)`, `getUint16(14, false)`.
- **Redis Ring Buffer & S3 Transcript Pipeline (`FR-302`, `FR-306`)**: Append every incoming audio frame to Redis Stream `room:{roomId}:audio_buffer` (`MAXLEN ~ 100`). When a `Final` segment completes, update `last_committed_seq`, trim older frames, and store live sentences in Redis ZSET `room:{roomId}:transcript_log` (dual-writing legacy `live_transcripts` List during transition). When room ends, compile to S3 (`master.json`, `.txt`, `.srt`, `.csv`) and record S3 key in PostgreSQL `room_transcripts`.
- **Graceful Handover (`FR-602`, `EP09-S1`)**: On `SIGTERM`, `DrainCoordinator` marks the worker `DRAINING` (`/health` returns `503`, new `/ingest` & `/subscribe` handshakes close with `1012`, active `/subscribe` clients are closed with `1012` to reconnect via `afterSeq`). Active `/ingest` sessions wait for the current utterance to reach `Final` (bounded by `drain_utterance_timeout_seconds`), flush STT and billing once (`check_room_lifecycle=False`), and send `{"event": "PREPARE_HANDOVER", "resumeFromSeq": last_committed_seq + 1, "reason": "TASK_DRAINING"}`. `AudioIngestClient` performs Make-Before-Break (keeps `retiringWs` until `Conn B` receives its first `STREAM_ACK`, falling back to `RECONNECTING` on error/timeout) and runs a `2s` ACK watchdog (`ackTimeoutMs`) for fast crash failover.

### 4.3. Cost Protection & Atomic Billing
- **Demand-Driven TTS (`FR-305`)**: Only invoke Amazon Polly for language `lang` if `HGET room:{roomId}:tts_count {lang} > 0`.
- **Partial Debounce (`FR-304`)**: Re-translate a `Partial` only when BOTH `>= 1s` passed AND $\ge 3$ new words were added, and only while the segment's total partial MT characters stay `<= 3x` its current length (keeps MT spend linear in sentence length). Hosts are billed strictly by live room duration and target language count (`5.00 Cr/min + 2.00 Cr/min/extra lang`); both Final and Partial MT characters are tracked only as platform AWS COGS (`usage_ledger.mt_cost`), never billed as credits.
- **Idempotent Billing, 3-Bucket Credit Deduction & Webhooks (`FR-502`, `FR-506`)**:
  - Meter usage **per second** on Redis (1s tick) and flush atomically to PostgreSQL (`wallets` deducting strictly in order `promo_credits -> plan_credits -> topup_credits` with `INSERT INTO usage_ledger` every 15s and immediately on `PAUSE`/`END_ROOM`/`QUOTA_EXHAUSTED`, plus a session summary row in `credit_ledger`). Every 1s tick also adds its usage to the Redis usage journal `wallet:{hostId}:journal:<roomId>` in the same Lua script as the deduction; a flush claims the journal under a token stored in the unique `usage_ledger.flush_token`, so a crashed worker's unflushed usage is recovered (next ingest session, next REST room state change, or the `CreditSweepWorker` journal step for abandoned rooms) and never billed twice; after a Redis data loss a session checks `usage_ledger.journal_seqs` before rewriting lost batches.
  - Enforce feature gates via `EntitlementGuard` backed by `plans.entitlements` (Redis-cached).
  - Payment webhooks MUST verify `HMAC-SHA256` signatures and enforce PostgreSQL `payment_transactions.transaction_id` unique constraint to prevent double-crediting.
  - Exclude any audio frames or characters from billing metrics if an AWS AI service returns a `5xx` error.
- **On-Demand AI Summary (`FR-407`)**: Only the Host can trigger `POST /api/v1/rooms/{roomId}/summary`; share-link viewers (`FR-409`) can only read a cached summary and never trigger Bedrock. Check `summary_status == "READY"` on PostgreSQL first; return cached `summary_s3_key` for free (`$0`) if present. Otherwise, invoke Bedrock once, save to S3 (`transcripts/{roomId}/summary/{generationId}.json`, following `room_transcripts.expires_at`), update `room_transcripts`, and deduct the Host's wallet once.

### 4.4. Local Development & Offline Testing Strategy
- Wrap all external AWS AI/Event services (`Transcribe`, `Translate`, `Polly`, `Bedrock`, `AppSync`) in `app/integrations/`.
- When `ENV=local` or `ENV=test` (no real AWS credentials), automatically inject mock clients and use `fakeredis` + local PostgreSQL container so the entire E2E flow and `pytest` suite run 100% offline.
- **Test File Organization Standard (Strict)**:
  - **Backend (`apps/backend/tests/`)**: Mirror `app/` 1-to-1 by layer and module.
    - `tests/api/test_<router>.py`: 1 file per router module (e.g., `test_auth.py`, `test_health.py`). Never create per-endpoint files like `test_auth_<action>.py`.
    - `tests/unit/<layer>/test_<module>.py`: 1 file per module under `core/`, `integrations/`, `models/`, `repositories/`, `schemas/`, `services/`, `utils/`. Never mix unit tests for `integrations/` or `services/` into `tests/api/`.
  - **Frontend (`apps/web/src/`)**: Co-locate tests next to the source file (`<name>.test.tsx` beside `<name>.tsx`, `<name>.test.ts` beside `<name>.ts`); keep multi-screen flow tests in `<domain>-flow.test.tsx`.
  - **Test Module Basename Uniqueness (Strict)**: `apps/backend` pytest runs in the default "prepend" import mode with no `__init__.py` inside `tests/` subdirectories, so every test module's bare filename MUST be globally unique across the entire `apps/backend/tests/` tree, not merely unique within its own folder — e.g. a second `test_base.py` under both `tests/unit/models/` and `tests/unit/repositories/`, or a new `tests/unit/core/exceptions/test_auth.py` colliding with the existing `tests/api/test_auth.py`, both abort collection with "import file mismatch". When the natural 1:1-mirrored name would collide, disambiguate by prefixing with the owning layer/domain instead (e.g. `test_model_base.py` / `test_repository_base.py`, `test_auth_exceptions.py`) — never leave the collision or rename the pre-existing file.
- **Mandatory Per-File Test Coverage (Strict)**:
  - Whenever ANY source file is created or modified (backend: `api/`, `core/`, `integrations/`, `models/`, `repositories/`, `schemas/`, `services/`, `ws/`, `workers/`; frontend: `app/`, `components/`, `lib/`, `worklets/`), you MUST add or update corresponding tests in its mirrored/co-located test file covering the added or changed behavior.
  - Never rely solely on high-level API/flow tests to skip unit tests for lower layers (`repositories/`, `services/`, `integrations/`, `models/`, `schemas/`, `core/`, `lib/`).

### 4.5. Mandatory Spec-Code Synchronization (Strict)
- **Single Source of Truth**: Code and Specifications (`docs/specs/01..04`, `docs/tasks/epics-and-sub-epics.md`, `AGENTS.md`) MUST ALWAYS stay synchronized. Never merge a feature, schema change, or API/business-rule adjustment that leaves specs out of date or contradicts them.
- **When Implementing a Feature**: Follow the exact API paths, HTTP methods, status codes, JSON field names, DB enums/columns, and business rules defined in `docs/specs/*`. If a spec conflict or intentional UX/security deviation arises, either align the code to the spec or update the spec in the **same PR** (with clear rationale).
- **Before Completing Any PR**: Verify that `AGENTS.md` (table count, module layout), `docs/tasks/epics-and-sub-epics.md` (Sub-Epic status & latest commit), and affected sections of `docs/specs/01..04` accurately reflect the actual code on the branch.

### 4.6. Domain-First Module Organization (Clean Code, Strict)
- **General Principle**: Organize code by business domain/concern, never by dumping unrelated conditions or classes into one growing flat file "because it was already there." A module (exceptions, schemas, services, repositories, utils, frontend components/lib helpers, etc.) that starts accumulating logic for more than one domain MUST be split into one file per domain under a package/folder — follow the precedent set by `core/exceptions/{base,auth,users,rooms,billing,summaries}.py` and `schemas/requests/{profile,security,avatar,billing_info,preferences}.py` in this refactor, not an arbitrary line-count threshold.
  - Signs a file needs splitting: it already mixes 2+ unrelated domains (e.g. auth errors and billing errors in one `exceptions.py`); its name is a catch-all (`misc.py`, `common.py`, `helpers.py`, `utils.py`) hiding what are really several single-responsibility pieces; or a new feature's code would be its 4th+ unrelated concern bolted onto an existing file.
  - Don't over-apply this: a file that already covers exactly one domain/concern, however many lines, does not need further splitting just for size — this is about cohesion, not line count (see the general YAGNI/no-premature-abstraction guidance this project already follows).
- **Backend Domain Exceptions**: `app/core/exceptions/` is a package, not a flat file. `base.py` holds ONLY generic, reusable, status-code-keyed classes (`NotFoundException`, `ForbiddenException`, `ConflictException`, etc.) plus `build_app_error_response()` / `register_exception_handlers()`. Every domain-specific error condition gets its own named subclass in the matching domain module (`auth.py`, `users.py`, `rooms.py`, `billing.py`, `summaries.py`, or a new domain module for a new bounded area) extending the correct base class, defaulting its prior `status_code`/`error_code`. Never raise a bare generic exception for a condition that already has (or deserves) a named subclass, and never add a new domain-specific class to `base.py`. Re-export every public class from `core/exceptions/__init__.py` so `from app.core.exceptions import X` keeps working for every caller.
- **Backend Schema Imports (No Barrels)**: `app/schemas/__init__.py`, `app/schemas/requests/__init__.py`, and `app/schemas/responses/__init__.py` MUST stay empty (doc-only, no re-exports). Always import schema classes directly from their owning submodule (e.g. `from app.schemas.requests.auth import LoginRequest`, `from app.schemas.responses.user import UserMeResponse`), never via a package-level re-export. Do not reintroduce barrels there, in routers, services, or tests.
- **Backend `utils/` vs `services/` (Strict)**: `app/utils/` holds ONLY pure functions and constants: no I/O, no imports from `models/`, `repositories/`, `services/`, `integrations/` or `ws/`, and no business rules. One file per concern (`time.py` = `ensure_utc`, `credits.py` = decimal constants + `ledger_bucket_breakdown` + `usd_to_cents`, `billing_display.py` = receipt/email formatters). A pure function that encodes a business rule (eligibility, pricing, plan behavior) belongs in a small `services/` module instead (e.g. `services/topup_pricing.py`). Reuse these helpers instead of redefining local copies (`_ensure_utc`, `TWO_DP = Decimal("0.01")`, inline bucket-breakdown dicts).
- **Frontend Domain Organization**: Keep following the existing convention — one component folder per domain (`components/admin/`, `components/auth/`, `components/dashboard/`, `components/profile/`, `components/products/`, `components/rooms/`, `components/billing/`, `components/marketing/` for the `/` landing sections), one `lib/<domain>-api.ts` per backend resource (`admin-api.ts`, `auth-api.ts`, `user-api.ts`, `room-api.ts`, `plan-api.ts`, `wallet-api.ts`), never a shared `components/common/` or `lib/helpers.ts` grab-bag for domain-specific logic. Cross-domain UI primitives (buttons, modals, inputs with no business logic) are the only things that belong in a shared/ui-kit location. Error translations live under `lib/errors/{error-codes,error-messages}.ts` (`VI`/`EN`), and UI dictionaries live under `lib/i18n/messages/<domain>.ts` (typed `vi`/`en` parity, default `"vi"`, persisted in `localStorage` key `voicebridge.locale`, static-export safe).
- **Function Size Gate (KISS)**: Backend `ruff check` enforces `C901` (mccabe `max-complexity = 12`) and `PLR0915` (`max-statements = 50`) on `app/` (tests and Alembic migrations are exempt). When a function hits the limit, split it into named steps (precedent: `RoomService.transition_state`, `AuthService._ensure_host_account_initialized`); never silence it with `# noqa`. Frontend: report API failures via `apiErrorMessage(error, fallback)` (`lib/api-base.ts`) instead of inline `error instanceof ApiError ? error.message : ...`.
- **Safe Module Splits/Relocations**: Before deleting or relocating a module, grep the WHOLE `apps/backend` (or `apps/web`) tree — `app/`/`src/` AND `tests/`, not just routers/pages — for every import path touching it. Barrel-style and indirect imports frequently hide in `services/`, `integrations/`, and test files, not only in `api/v1/*.py`.

### 4.7. Complexity-First Review: KISS & DRY (Strict)
- **Review Priority**: When reviewing (or self-reviewing before a PR) ANY added or modified code, assess its complexity FIRST, before style or naming nits. Check that each changed function/component does one thing, how many branches and nesting levels it has, whether it is long or holds a lot of state, and whether it copies logic that already exists elsewhere.
- **Too Complex → Refactor in the Same PR**: If the changed code is too complex (it trips the `C901`/`PLR0915` gate in §4.6, mixes several responsibilities, or nests deeply), refactor it before merging. The refactor must meet BOTH criteria:
  - **KISS**: split into small named steps, each with one responsibility, and prefer the simplest design that works. No speculative abstraction, generic framework, or config layer for a single use.
  - **DRY**: reuse the existing shared helpers (§4.6) instead of copying them. Extract new shared code only once the same logic repeats (rule of three) and the copies keep the same semantics. Never merge look-alike code whose behavior differs (e.g. different rounding/defaults), since that silently changes behavior.
  - A local KISS/DRY refactor of the touched code may ship in the same PR, but it must not change behavior, and the existing test assertions must stay unchanged.
- **Architectural Changes → Separate PR**: If reducing the complexity needs an architectural change, do it in a dedicated `refactor(<scope>)` PR, never mixed into a feature or fix PR. Architectural changes include moving or splitting modules or layers, changing module boundaries or dependency direction, changing a public API, WebSocket or DB contract, or reorganizing a whole domain. That PR must:
  - be behavior-preserving, unless the behavior change is explicitly called out;
  - keep or extend test coverage;
  - update specs/`AGENTS.md` per §4.5.
- **Split large restructurings**: a large restructuring goes in sequential PRs, each landed before the next starts (precedent: the 7-PR refactor #58–#64).
- **Behavior Changes Found During Refactor**: Bugs or security gaps found while refactoring (e.g. a missing URL check) go into their own `fix` PR (precedent: #65), never into the refactor PR.

---

## 5. Mandatory Verification Commands

Always run the corresponding verification suite before claiming a task is complete:

```bash
# Backend (apps/backend)
cd apps/backend
uv run ruff check .                  # Linter
uv run mypy app                      # Typecheck
uv run pytest -v                     # Async Unit & Integration Tests

# Frontend (apps/web)
cd apps/web
pnpm lint                            # ESLint
pnpm typecheck                       # tsc --noEmit
pnpm test --run                      # Vitest
pnpm build                           # Next.js Standalone Build

# Docker Build (When modifying Dockerfiles or packaging config)
docker build -t voicebridgeai/backend:test ./apps/backend
docker build -t voicebridgeai/web:test ./apps/web
```

---

## 6. Language, Code Style & Git Conventions

- **Language Override (Project-level rule overriding global defaults)**:
  - **User Communication**: Communicate with the user in **Vietnamese** (keep technical terms in English).
  - **Code Comments & Docstrings**: ALWAYS write in **English** (explain `WHY`, not `WHAT`).
  - **Code Identifiers**: Write all variables, functions, classes, filenames, API paths, and JSON/DB keys in **English** (`snake_case` for Python, `camelCase` / `PascalCase` for TypeScript and JSON).
  - **No Hardcoded Vietnamese in Source Code (Strict)**: NEVER write hardcoded Vietnamese text anywhere in backend (`apps/backend/app/`) or frontend (`apps/web/src/`) source code (including comments, logs, API/WebSocket messages, JSX copy, or inline fallbacks). The **ONLY** allowed locations for Vietnamese strings in code are the frontend Vietnamese i18n dictionaries (`apps/web/src/lib/i18n/messages/*.ts` `vi` entries and `ERROR_MESSAGES_VI` / `WS_CONTROL_MESSAGES_VI` / `formatRetryAfterVi` in `apps/web/src/lib/errors/error-messages.ts`). Two narrow exceptions inside those dictionaries: language endonyms (e.g. `"Tiếng Việt"` in a language picker) and locale-independent sample content shared by both locales (the `DEMO_LINES` of `messages/home.ts` and sample translation lines in `messages/marketing.ts`) may appear in `en` entries too. All backend REST/WS responses and logs MUST emit English diagnostic messages paired with machine-readable `error.code` / `reason` keys for frontend translation.
- **Git & Commit Conventions**:
  - **Commit Messages**: ALWAYS write in **English** and strictly follow **Conventional Commits** (`<type>(<scope>): <subject>`, e.g., `feat(backend): add per-second credit billing worker`, `fix(web): handle websocket handover event`, `docs(specs): update credit plans schema`). Allowed types: `feat`, `fix`, `perf`, `refactor`, `docs`, `test`, `build`, `ci`, `chore`.
  - **Pull Request Template (Strict)**: When creating or updating a Pull Request, ALWAYS follow [.github/pull_request_template.md](.github/pull_request_template.md) verbatim (Conventional Commits PR title, non-empty `## Summary`, at least one checked option under `## Type of Change`, `## Changes Made`, `## Verification & Testing`, and `## Checklist`). Always write the PR description to a UTF-8 file and pass it via `gh pr create/edit --body-file <file>` to prevent shell-escape or control-character mangling.
  - **NO AI Attribution / Co-Author**: STRICTLY FORBIDDEN to add `Co-Authored-By:` trailers, AI signatures, or any "Generated with..." taglines to commit messages or pull requests.
  - **NEVER Commit Brainstorming or Implementation Plans**: Files under `docs/superpowers/`, `docs/plans/`, or any brainstorming/implementation plan artifacts MUST NEVER be staged or committed to Git.
  - **Explicit Trigger**: Never run `git commit` or `git push` unless explicitly instructed by the user. Never use `git add .` (stage specific files only).
- **Security**:
  - Never hardcode or log secrets, tokens, or API keys.
  - In GitHub Actions workflows (`.github/workflows/*.yml`), ALWAYS pin third-party actions to a full 40-character commit SHA (with a version comment, e.g., `uses: actions/checkout@11bd71901bbe5b1630ceea73d27597364c9af683 # v4.2.2`), never use mutable tags like `@v4` or `@v5`.
