# AxiomArc Backend (`backend/`)

FastAPI backend for **AxiomArc (PS-4: The Tutor That Refuses to Give the Answer)**.

---

## 1. Backend Architecture

```
backend/
  .env.example                  # Sanitized environment template
  requirements.txt              # Python dependencies
  main.py                       # FastAPI app factory, CORS, request logging, error handlers
  dependencies.py               # Settings, UserContext, repository & service providers
  core/
    config.py                   # Typed Settings (SecretStr for GEMINI_API_KEY)
    errors.py                   # AppError hierarchy & unified ErrorResponse handlers
    logging.py                  # RedactingFilter masking API keys, tokens, and emails
  schemas/
    common.py                   # HealthResponse, ErrorResponse, Language ("en" | "hi")
    tutor.py                    # GeminiExtractionPayload, TutorExtractResponse
    attempts.py                 # Attempt create/update/confirm/check/reveal/submit schemas
    history.py                  # HistoryResponse (class | private)
    insights.py                 # ClassInsightsResponse, MisconceptionCount
  services/
    tutor_service.py            # Google Gemini image-to-text extraction (OCR only)
    math_parser.py              # Restricted allowlisted math parser (no eval/sympify)
    math_verifier.py            # SymPy step-by-step verifier & misconception categorizer
    hint_ladder.py              # 3-rung EN/HI hint ladder & post-unlock SymPy solver
    localization.py             # EN/HI translations for categories, statuses, explanations
    attempt_repository.py       # AttemptRepository & InsightsRepository protocols
    in_memory_repository.py     # In-memory repository until database/ is integrated
    attempt_service.py          # Confirmation gate, attempt lifecycle, reveal policy
    insights_service.py         # Teacher analytics with small-group suppression
  routers/
    health.py                   # GET /api/health
    tutor.py                    # POST /api/tutor/extract
    attempts.py                 # /api/attempts* endpoints
    history.py                  # GET /api/history
    insights.py                 # GET /api/classes/{id}/insights
  tests/                        # Automated unit, integration, and regression suite
```

---

## 2. Installation Instructions

From the repository root (`AxiomArc/`):

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
```

---

## 3. Environment Variables

Copy `backend/.env.example` to `backend/.env` (never commit `backend/.env`):

| Variable | Default | Purpose |
|---|---|---|
| `APP_NAME` | `AxiomArc API` | FastAPI application title |
| `APP_ENV` | `development` | `development`, `test`, or `production` |
| `DEBUG` | `false` | Debug flag |
| `LOG_LEVEL` | `INFO` | Logging verbosity |
| `CORS_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173` | Comma-separated allowed frontend origins |
| `GEMINI_API_KEY` | *(empty)* | Server-only Google Gemini Developer API key |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Agreed Gemini Flash-Lite model ID |
| `GEMINI_TIMEOUT_SECONDS` | `15.0` | Bounded timeout for Gemini extraction calls |

---

## 4. Gemini API Configuration

- Uses the official `google-genai` Python SDK (`google.genai.Client`).
- `GEMINI_API_KEY` is stored as `pydantic.SecretStr`, never serialized in `/api/health` or error responses, and redacted from logs by `RedactingFilter`.
- Verify `gemini-3.5-flash-lite` availability with your deployment API key before live demo.
- Gemini is **strictly restricted** to OCR/transcription (`problemText`, `equations`, `lines`, `uncertainSpans`, `readable`, `confidence`). It never grades, generates hints, or solves problems.
- Single bounded call (no infinite retries); on quota (`429`), timeout, missing key, or malformed JSON, `/api/tutor/extract` returns `extractionStatus: "unavailable"` with `manualEntryAllowed: true`.

---

## 5. Running FastAPI Locally

```powershell
uvicorn backend.main:app --reload --port 8000
```

- Health check: `http://127.0.0.1:8000/api/health`
- Interactive OpenAPI docs (non-production): `http://127.0.0.1:8000/api/docs`

---

## 6. API Endpoints & Example Payloads

All routes are mounted under `/api`:

| Method & Path | Purpose |
|---|---|
| `GET /api/health` | Service liveness (`geminiConfigured` boolean, never leaks key) |
| `POST /api/tutor/extract` | Upload one image (`multipart/form-data`, ≤ 10 MB, JPEG/PNG/WEBP/HEIC) |
| `POST /api/attempts` | Start class or private attempt (`awaiting_confirmation`) |
| `GET /api/attempts/{id}` | Resume an owned attempt |
| `PATCH /api/attempts/{id}` | Save draft working or switch language without losing progress |
| `POST /api/attempts/{id}/confirm` | Confirm/correct extracted problem, equations, and working |
| `POST /api/attempts/{id}/check` | Verify confirmed numbered steps with SymPy |
| `POST /api/attempts/{id}/reveal` | Explicit server-gated final answer reveal |
| `POST /api/attempts/{id}/submit` | Finalize attempt submission |
| `GET /api/history?mode=class\|private` | List owned attempts separated by mode |
| `GET /api/classes/{id}/insights` | Teacher-only aggregate misconception counts |

### Shared Check Example (`POST /api/attempts/{id}/check`)

**Request:**
```json
{
  "lines": ["2x+3=11", "2x=14"],
  "language": "en"
}
```

**Response:**
```json
{
  "status": "incorrect",
  "firstWrongLine": 2,
  "category": "SIGN_ERROR",
  "categoryLabel": "Sign Error",
  "hint": "What should you subtract from both sides?",
  "answerLocked": true,
  "explanation": "Removing +3 requires subtracting 3 from both sides, not adding it.",
  "verification": "symbolic",
  "statusLabel": "Incorrect",
  "verificationLabel": "Symbolic (SymPy)",
  "language": "en",
  "attemptCount": 1,
  "hintProgress": 1,
  "hintLevel": 1,
  "hintLadderCompleted": false
}
```

---

## 7. Extraction Confirmation Flow

1. Upload photo to `POST /api/tutor/extract` → returns `extractionStatus`, `problemText`, `equations`, `lines`, `uncertainSpans`, and `requiresConfirmation: true`.
2. Create attempt via `POST /api/attempts` (`confirmationStatus: "awaiting_confirmation"`).
3. Student reviews/edits and calls `POST /api/attempts/{id}/confirm`.
4. `POST /api/attempts/{id}/check` rejects unconfirmed attempts with `409 CONFIRMATION_REQUIRED`.
5. Confirmed text is stored and reused across retries and `en`/`hi` language switches without calling Gemini again.

---

## 8. SymPy Verification Rules

- **Restricted Parser (`math_parser.py`):** Custom tokenizer + recursive-descent parser building SymPy AST nodes directly from allowlisted tokens (`0-9`, single-letter variables, `+`, `-`, `*`, `/`, `^`/`**` up to exponent `6`, `(`, `)`, and at most one `=`). Never uses `eval()` or `sympify()`.
- **Consecutive Step Equivalence (`math_verifier.py`):** Compares consecutive equations via polynomial difference, non-zero scalar ratio, and `solveset` equivalence; compares standalone expressions via `simplify(E1 - E2) == 0`.
- **Critical Rule:** If any earlier step is unsupported or unparseable, verification stops immediately and returns `status: "unverified"`, `firstWrongLine: null`, `verification: "unverified"`—never blaming a later step.

---

## 9. Hint Ladder & Answer Reveal Policy

- **3-Rung Bilingual Hint Ladder (`hint_ladder.py`):** Progressive hints in English (`en`) and Hindi (`hi`) for `SIGN_ERROR`, `OPERATION_ERROR`, `FACTORING_ERROR`, `EQUIVALENCE_ERROR`, and `ARITHMETIC_ERROR`.
- **Genuine Attempt Tracking:** Duplicate submissions (`lines == last_checked_lines`) and `unverified` inputs do not increment `attemptCount` or `hintProgress`.
- **Server-Enforced Reveal (`POST /api/attempts/{id}/reveal`):**
  - Unlocks **only** when `attempt_count >= 3` OR `hint_progress >= 3`.
  - Client-supplied flags (`answerLocked: false`, `force: true`, etc.) are ignored.
  - Locked responses return `answerLocked: true` and `finalAnswer: null`.

---

## 10. Database Interfaces Used

Defined in `backend/services/attempt_repository.py` for Ram's `database/` layer to implement:

- `AttemptRepository`: `create_attempt`, `get_attempt`, `save_attempt`, `list_attempts_by_owner`
- `InsightsRepository`: `get_class_owner`, `record_misconception`, `get_distinct_student_misconception_counts`

Currently backed by `InMemoryAttemptRepository` (`backend/services/in_memory_repository.py`) until `database/` is merged.

---

## 11. Test Execution Commands

```powershell
python -m pytest backend/tests -v
```

---

## 12. Supported Mathematical Topics & Limitations

- **Supported:** Single-variable Class 10 linear and quadratic equations/expressions (degree ≤ 2), including factoring, expansion, sign rearrangement, constant multiplication/division, and root preservation.
- **Unsupported (`unverified`):** Multi-variable systems, degree > 2, transcendental functions (`sin`, `cos`, `log`), inequalities, `±`, and unit conversions.
- **Auth Placeholder:** `get_current_user` in `backend/dependencies.py` currently reads `X-User-Id` / `X-User-Role` headers until HttpOnly session cookies from `database/` are wired during integration.
