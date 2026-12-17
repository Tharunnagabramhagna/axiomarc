# AxiomArc Classroom Administration & 1M-User Scalability Design

> **Implemented vs. Planned**: Sections 1–4 describe behavior **implemented and verified in this repository** (on disposable SQLite WAL locally; live PostgreSQL/Gemini require external credentials). Sections 5–7 define the **1,000,000-user system design, capacity targets (SLOs, not runtime guarantees), and staged cloud rollout architecture**.

---

## 1. Classroom Capacity, Lifecycle & Schema

- **Supported capacities**: Discrete multiples of 100 in `[100, 1000]` (`100, 200, ..., 1000`; default `100`).
- **Database enforcement** ([database/models.py](../database/models.py)):
  - `classes.max_students INTEGER NOT NULL DEFAULT 100` with `CHECK (max_students IN (100,200,...,1000))`.
  - `classes.enrollment_open BOOLEAN NOT NULL DEFAULT true`.
  - `classes.request_id VARCHAR(64)` with `UNIQUE (teacher_id, request_id)` for retry-safe class creation.
  - `memberships`: `UNIQUE (class_id, student_id)`, `ix_memberships_student_id`, and `ix_memberships_class_joined` (`class_id, joined_at, id`).
  - `sessions`: `ix_sessions_expires_at` alongside unique `token_hash`.
- **Alembic migrations**:
  - `3b9c1d2e3f4a`: Audits existing `classes` joined with `COUNT(memberships.id)` prior to adding `ck_classes_max_students`, upsizes `101..1000` rooms safely, and blocks with `RuntimeError` if `enrolled > 1000`.
  - `4c1d2e3f4a5b`: Canonicalizes legacy `classes.join_code` values (`UPPER(TRIM(...))`, blocking safely on canonical collision), adds `ix_memberships_class_joined`, and pairs with ORM `@validates("join_code")` so `get_class_by_join_code` uses the `ix_classes_join_code` B-tree index cleanly.
  - **Single-run Cloud Run rollout**: Execute `alembic upgrade head` once in a dedicated Cloud Run Job (before shifting revision traffic), never inside concurrent web instance boot.

---

## 2. Concurrency-Safe Unique Join Codes & Collision Math

- **Alphabet**: 31-character human-readable set `ABCDEFGHJKMNPQRSTUVWXYZ23456789` (omits `0, O, 1, I, L`).
- **Format**: `ARC` + 7 `secrets.choice` characters (10 chars total), preserving backward lookup compatibility with legacy 6–8 char `ARC...` codes via `UPPER(TRIM(join_code))`.
- **Code-space & birthday collision math**:
  - Total codes: $N = 31^7 = 27,512,614,111$ (~34.68 bits of entropy).
  - For $k = 100,000$ active classrooms: single-draw collision probability is $10^5 / 2.75 \times 10^{10} \approx 3.63 \times 10^{-6}$ (~0.00036%). Across $r = 8$ retries, exhaustion probability is $\approx (3.6 \times 10^{-6})^8 \ll 10^{-43}$.
  - Even at $k = 1,000,000$ active classrooms: single-draw collision probability is $\approx 3.63 \times 10^{-5}$ (~0.0036%); cumulative probability of $\ge 1$ collision before 1M classes without retry is bounded by birthday bound $\approx 1 - e^{-k^2 / (2N)}$, which DB savepoint/transaction retries (`MAX_CODE_RETRIES = 8` catching `IntegrityError` on `classes.join_code`) resolve transparently without process-local locks.

---

## 3. Atomic Enrollment & Classroom Admin API Contracts

- `POST /api/classes` (`201 Created`): Accepts `{ name, maxStudents=100, enrollmentOpen=true, requestId? }`. Idempotent on `(teacher_id, requestId)` (`409 REQUEST_ID_CONFLICT` on mismatched replay), retries `join_code` collisions up to 8 times (`503 CLASS_CODE_GENERATION_FAILED` if exhausted).
- `POST /api/classes/join` (`200 OK`): Acquires `BEGIN IMMEDIATE` (SQLite) / `SELECT ... FROM classes ... FOR UPDATE` (PostgreSQL). Evaluates in strict order:
  1. Valid trimmed/upper code? -> else records per-user fail rate limit (`429 RATE_LIMITED`) and returns `404 CLASS_CODE_NOT_FOUND`.
  2. Already enrolled (`Membership` exists)? -> returns `409 ALREADY_ENROLLED` (consumes 0 seats; unaffected by paused/full status).
  3. `not enrollment_open`? -> returns `403 ENROLLMENT_PAUSED`.
  4. `COUNT(Membership.id) >= max_students`? -> returns `409 CLASSROOM_FULL`.
  5. Inserts `Membership` (with `IntegrityError` catch fallback -> `409 ALREADY_ENROLLED`).
- `PATCH /api/classes/{id}` (`200 OK`): Owner teacher updates `maxStudents` / `enrollmentOpen`; rejects reductions below current enrollment (`409 CAPACITY_BELOW_ENROLLMENT`).
- `POST /api/classes/{id}/regenerate-code` (`200 OK`): Owner teacher with `{ confirm: true }` rotates `join_code` atomically; old code immediately rejects new joins (`404`), keeping existing members & assignments intact.
- `GET /api/classes/{id}/students?page=1&pageSize=25&q=` (`200 OK`): Owner-only paginated, searchable roster (`max 100/page`, escaped `LIKE` filter across student name/email), exposing `{id, name, email, joinedAt}` (never hashes/tokens).

---

## 4. Rate Limiting & Resource Protection ([backend/core/rate_limit.py](../backend/core/rate_limit.py))

- **Scope caveat**: Currently implemented as an **active-bucket-preserving LRU process-local** sliding window (`_MAX_BUCKETS = 50,000`; low-hit noise probes are evicted before throttled/active buckets). Multi-instance Cloud Run production requires shared edge/backing enforcement (Cloud Armor + Memorystore Redis).
- **NAT-fair & anti-stuffing keying** (avoids locking out an entire school sharing one public IP while blocking distributed/concurrent bursts):
  - Failed `/auth/login`: atomic `in_flight` slot reservation inside `SlidingWindowRateLimiter` blocks concurrent TOCTOU `scrypt` floods before `verify_password()` runs, across `(normalized_email, peer_ip)` (`10/min`), account-global `login_fail_acct:{email}` (`30/min`), and `login_fail_ip:{ip}` (`120/min`).
  - Registration `/auth/register`: `register_ip:{peer_ip}` (`60/min`).
  - Failed `/classes/join`: `join_fail:user:{student_id}` (`12/min`).
  - Class creation (`30/min`), math checks (`120/min`), Gemini extraction (`20/min`): keyed by `user:{id}`.
  - Bounded outbound Gemini concurrency via per-loop `asyncio.Semaphore(gemini_max_concurrency=8)` + SHA-256 byte cache (`_MAX_CACHE_ENTRIES=64`) on extraction only (never cross-user feedback caching).

---

## 5. One-Million-User System Design & Workload Model *(Planning Assumptions)*

| Metric | Modeled Peak Scenario | 2x Short Burst Scenario | Notes |
|---|---:|---:|---|
| Registered Users | 1,000,000 | 1,000,000 | Planning population |
| Active Fraction | 1% (`10,000` concurrent active) | `20,000` burst | School-bell / exam peak |
| API Rate / Active User | 6 req/min (`0.1` req/s) | 12 req/min (`0.2` req/s) | Think time = 10s/req |
| **Aggregate Throughput** | **~1,000 RPS** | **~2,000 RPS** | Distributed across mix below |

### Traffic Distribution & Resource Estimates at ~1,000 RPS Peak

| Workload Tier | % Traffic | Est. Peak RPS | Resource Profile |
|---|---:|---:|---|
| Read classroom/assignments/history (`GET /classes`, `/history`) | 45% | 450 | Fast indexed Postgres reads + JSON serialization |
| Typed SymPy step verification (`POST /attempts/{id}/check`) | 22% | 220 | CPU-bound (`~5.2ms` `Poly` degree `1/2` solve path locally; fallback `sp.solveset`) + atomic `StepCheck` write (~15.7 RPS measured single-process) |
| Auth (`POST /auth/login`, `/register`, `GET /me`) | 15% | 150 | Indexed session lookup (cheap) + `scrypt` N=16384 (`~50–100ms` login/reg only) |
| Class join / create / admin (`POST /classes/join`, etc.) | 8% | 80 | Row-locked `Class` tx (`<5ms` hold time) |
| Gemini image extract (`POST /tutor/extract`) | 5% | 50 (~3,000 RPM) | External multimodal latency (`1–4s`), bounded semaphore + retry-free fail-open manual entry |
| Teacher analytics (`GET /classes/{id}/insights`) | 5% | 50 | `GROUP BY misconception_category` with `COUNT(DISTINCT student_id)` |

- **Compute & Memory Estimate**:
  - Cheap async + DB read routes consume minimal CPU (`<5ms`); CPU is dominated by ~220 SymPy checks/sec (`~11–20 vCPU-seconds/s`) + ~20 logins/reg/sec (`~2 vCPU-seconds/s`). With 50% headroom for 2x burst: **24–32 vCPUs** across **12–16 Cloud Run instances** (2 vCPU / 2 GiB RAM each, concurrency 80).
- **Database Connection Budget** (`backend/dependencies.py` defaults):
  - Formula: `Total = max_instances × workers_per_instance × (pool_size + max_overflow) + admin_reserve`.
  - Default per process: `db_pool_size = 10`, `db_max_overflow = 10` (max `20` connections/process).
  - Example Cloud Run limit: **15 max instances × 1 uvicorn worker × 20 max conns = 300 max backend connections**.
  - Target managed PostgreSQL tier (`>= 400 max_connections` or Cloud SQL + **PgBouncer transaction pooling** sizing pool down to ~150 backend server conns + 20 reserved administrative connections) prevents unbounded autoscaling exhaustion.
- **Storage & Gemini Quotas**:
  - 1M users + 50k classes + 20M `Membership` + 50M `StepCheck` JSON rows ≈ **35–60 GB** indexed Postgres storage over Year 1 (`~50–100 GB` provisioned SSD with PITR + automated daily snapshots).
  - At 50 extract RPS (`3,000 RPM`) + optional hints, paid-tier Gemini RPM/TPM quota (~5M TPM) or queue-backed throttling is required; image uploads are never stored on container disk (stream-capped at 10 MB image / 11 MB HTTP body in memory).
- **Staged Infrastructure Scaling**:
  1. **Stage 1 (0–10k active / buildathon–early launch)**: Cloud Run (`min=1, max=15`) + Cloud SQL PostgreSQL (`pool_size=10, max_overflow=10`) + Vercel Edge CDN/proxy.
  2. **Stage 2 (10k–100k concurrent)**: Add Cloud Armor IP/bot WAF + Memorystore Redis for distributed rate limiting + PgBouncer connection pooling + PostgreSQL Read Replica for `/classes` & `/insights`.
  3. **Stage 3 (1M+ population bursts)**: Isolate CPU-heavy SymPy worker pool / Dedicated CPU service behind `/api/attempts/*/check` from I/O API tier + partitioned `step_checks` & automated session cleanup cron using `ix_sessions_expires_at`.

---

## 6. Service-Level Objectives *(Targets Only — Not Proven Runtime Guarantees)*

- Zero duplicate `join_code`, over-enrolled classrooms, duplicate `Membership`s, or post-submit `StepCheck` mutations.
- Unexpected HTTP `5xx` rate `< 0.1%` under normal supported traffic.
- `GET /api/health` P95 `< 50 ms` under mixed check concurrency.
- Cheap reads P95 `< 300 ms`, classroom writes P95 `< 500 ms`, supported SymPy checks P95 `< 1,500 ms`.

---

## 7. Operations, Commands & Monitoring Checklist

- **Local migrations**: `DATABASE_URL="sqlite:///./local.db" alembic upgrade head`
- **PostgreSQL migrations & verification**: `set TEST_POSTGRES_URL=postgresql+psycopg://...` and run `alembic upgrade head` + `pytest backend/tests tests/test_full_stack_integration.py database/tests`
- **Load test command**: `.venv\Scripts\python.exe tests/load/load_test.py --stages 10,50,100,250 --rounds-per-vu 3 --soak-seconds 45 --mode closed` (enforces `high_contention_join` DB membership invariant and rejects non-localhost targets unless `--allow-remote-target` is set).
- **Monitoring / Alerting**: Alert on `http_5xx_rate > 0.1%`, `db_pool_timeout`, `event=class_code_generation_failed`, `event=capacity_rejected` spikes, `gemini_quota_exceeded`, and WAL/Postgres replication lag. Logs attach `X-Request-Id` and mask secrets, tokens, and student emails via `RedactingFilter`.
