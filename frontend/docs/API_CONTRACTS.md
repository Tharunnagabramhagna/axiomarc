# API status and contracts

Verified against the attached **Buildathon 1.0 / Stark Visions / PS-4 Engineering Handoff** (pages 1–3), **Official PS-4 Problem Statement** (page 6), and `origin/main:README.md` (`55da012`).

As of `88ff7bb`, no `feat/backend`, `feat/database`, or `tutor-engine` branch exists on `origin`, and no backend server is running on port `8000`. All `/api/*` routes below are **proposed contracts only** until implemented and verified on the backend.

## Proposed routes from Engineering Handoff (all under `/api`)

| Route                              | Method        | Status in frontend | Proposed Handoff contract & integration notes                                                                                                                                                                                                                                                  |
| ---------------------------------- | ------------- | ------------------ | ---------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `/api/health`                      | `GET`         | Proposed only      | Simple health check for deployment                                                                                                                                                                                                                                                             |
| `/api/auth/login`                  | `POST`        | Proposed only      | Email/password session (`HttpOnly` cookie); returns role and preferred language. Self-signup (`/auth/register`) is out of scope for `frontend/`                                                                                                                                                |
| `/api/auth/logout`                 | `POST`        | Wired (live)       | Clears server session cookie                                                                                                                                                                                                                                                                   |
| `/api/me`                          | `GET`         | Probed only        | `session()` probes `/api/me` and treats unmapped `200` as `unavailable` until exact response shape is confirmed                                                                                                                                                                                |
| `/api/me`                          | `PATCH`       | Proposed only      | Updates preferred language (`en` \| `hi`)                                                                                                                                                                                                                                                      |
| `/api/classes`                     | `GET`, `POST` | Proposed only      | Teacher creates class + code; lists only authorized classes                                                                                                                                                                                                                                    |
| `/api/classes/join`                | `POST`        | Proposed only      | Signed-in student joins via code (code never grants teacher access)                                                                                                                                                                                                                            |
| `/api/assignments/import`          | `POST`        | Proposed only      | Imports selectable-text PDF/`pypdf` or `.docx`/`python-docx` into editable draft; UI honestly reports unavailable                                                                                                                                                                              |
| `/api/assignments`                 | `POST`        | Proposed only      | Create/update manual assignment draft                                                                                                                                                                                                                                                          |
| `/api/assignments/{id}/publish`    | `POST`        | Proposed only      | Verifies teacher owns class; students only see published assignments; never expose answer keys                                                                                                                                                                                                 |
| `/api/classes/{id}/assignments`    | `GET`         | Proposed only      | Lists assignments for an authorized class                                                                                                                                                                                                                                                      |
| `/api/tutor/extract`               | `POST`        | Proposed only      | `multipart/form-data` image upload; returns `{ problem, lines, uncertain }` via Gemini `gemini-3.5-flash-lite` (OCR only, not grading)                                                                                                                                                         |
| `/api/attempts`                    | `POST`        | Proposed only      | Start/create attempt (`mode`, `task`/question, working)                                                                                                                                                                                                                                        |
| `/api/attempts/{id}`               | `PATCH`       | Proposed only      | Save/resume working on owned attempt                                                                                                                                                                                                                                                           |
| `/api/attempts/{id}/check`         | `POST`        | Wired (partial)    | Sends `{ lines, language }`; live decoder accepts documented `incorrect` shape (`status`, `firstWrongLine`, `category`, `hint`, `answerLocked`, optional `explanation`, `verification`). Backend must support `correct` and `unsupported`/`unverified` responses before expanding live decoder |
| `/api/attempts/{id}/reveal`        | `POST`        | Proposed only      | Separate server action; unlocks only after >= 3 meaningful attempts or explicit request after hint ladder                                                                                                                                                                                      |
| `/api/attempts/{id}/submit`        | `POST`        | Proposed only      | Submits owned classwork attempt                                                                                                                                                                                                                                                                |
| `/api/history?mode=class\|private` | `GET`         | Proposed only      | Lists owned history cleanly separated between `class` and `private`                                                                                                                                                                                                                            |
| `/api/classes/{id}/insights`       | `GET`         | Proposed only      | Distinct-student misconception counts with small-group suppression; excludes Private Practice                                                                                                                                                                                                  |

## Fixture vs live contract differences to map on integration

1. **Classroom snapshot vs REST split**: Fixture mode (`dev/school.ts`) serves `GET /__fixtures/school` (`{ rooms, assignments }`), whereas the Engineering Handoff splits `GET /api/classes` and `GET /api/classes/{id}/assignments`. `src/services/api/classroom.ts` must map both endpoints when live backend contracts land.
2. **Attempt persistence split**: Fixture mode uses `POST /__fixtures/save` and `POST /__fixtures/load`, whereas the Handoff defines `POST /api/attempts` and `PATCH /api/attempts/{id}` (plus `GET` or resume payload). Exact response schemas (`version`, `submitted`, timestamps) must be confirmed against `feat/backend`.
3. **Check response statuses**: Live `study.check()` currently parses `incorrect` strictly (`status: 'incorrect'`); update to `feedback` union once `feat/backend` confirms exact `correct` and `unverified`/`unsupported` status strings.

## Shared `check` payload example

From Engineering Handoff (page 2) and `origin/main:README.md` (`55da012`):

Request (`POST /api/attempts/{id}/check`):

```json
{
  "lines": ["2x+3=11", "2x=14"],
  "language": "en"
}
```

Response (`incorrect`):

```json
{
  "status": "incorrect",
  "firstWrongLine": 2,
  "category": "SIGN_ERROR",
  "hint": "What should you subtract from both sides?",
  "answerLocked": true
}
```

(`origin/main:README.md` additionally includes optional `"explanation"` and `"verification": "symbolic"`, which `study.ts` already accepts.)

## Security and fixture boundaries

- The backend owns step verification (SymPy allowlisted parser, never raw student eval), meaningful attempt counting, ownership/role enforcement, small-group suppression, and final answer reveal. Locked responses must omit the final answer. Never infer an unlock locally.
- Production builds (`import.meta.env.DEV === false` or `MODE !== 'fixtures'`) strip all fixture credentials and `/__fixtures` endpoints at build time and never fall back to fixtures on live API failure.
- Development fixtures live in `frontend/dev/` and activate only via `vite --mode fixtures` (`npm run dev:fixtures`).
