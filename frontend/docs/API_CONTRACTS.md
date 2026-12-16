# API status and contracts

No backend or `tutor-engine` branch was present in this repository during frontend development, and the original Technical Handoff PDF and Team Plan PDF were unavailable for direct inspection.

`origin/main:README.md` (`55da012`) and the General chat handoff document the planned `/api` surface below as **unimplemented** on the backend.

## Verified vs proposed routes

| Route                           | Method        | Status in repo  | Notes                                                                                         |
| ------------------------------- | ------------- | --------------- | --------------------------------------------------------------------------------------------- |
| `/api/health`                   | `GET`         | Proposed only   | Service health check                                                                          |
| `/api/auth/login`               | `POST`        | Proposed only   | Session-cookie login; sign-in disabled in production until payload is confirmed               |
| `/api/auth/logout`              | `POST`        | Wired (live)    | Called on sign-out in non-fixture builds                                                      |
| `/api/me`                       | `GET`         | Probed only     | `session()` probes `/api/me` and treats missing response mapping as `unavailable`             |
| `/api/me`                       | `PATCH`       | Proposed only   | Language preference update                                                                    |
| `/api/classes`                  | `GET`, `POST` | Proposed only   | Teacher/student class list and creation                                                       |
| `/api/classes/join`             | `POST`        | Proposed only   | Student join by class code                                                                    |
| `/api/assignments`              | `POST`        | Proposed only   | Create/update assignment draft                                                                |
| `/api/assignments/import`       | `POST`        | Proposed only   | PDF/DOCX import; UI explicitly reports unavailable                                            |
| `/api/assignments/{id}/publish` | `POST`        | Proposed only   | Publish draft assignment                                                                      |
| `/api/classes/{id}/assignments` | `GET`         | Proposed only   | Class assignment listing                                                                      |
| `/api/tutor/extract`            | `POST`        | Proposed only   | Image OCR/transcription (`multipart/form-data`)                                               |
| `/api/attempts`                 | `POST`        | Proposed only   | Create/save attempt                                                                           |
| `/api/attempts/{id}`            | `PATCH`       | Proposed only   | Update saved attempt working                                                                  |
| `/api/attempts/{id}/check`      | `POST`        | Wired (partial) | Sends `{ lines, language }`; live decoder currently accepts documented `incorrect` shape only |
| `/api/attempts/{id}/reveal`     | `POST`        | Proposed only   | Backend-authorized final answer reveal                                                        |
| `/api/attempts/{id}/submit`     | `POST`        | Proposed only   | Final submission of assigned classwork                                                        |
| `/api/history?mode=class`       | `GET`         | Proposed only   | Assignment history (separate from private practice)                                           |
| `/api/history?mode=private`     | `GET`         | Proposed only   | Private Practice history                                                                      |
| `/api/classes/{id}/insights`    | `GET`         | Proposed only   | Aggregate misconception counts with small-group suppression                                   |

## Documented `check` payload example

From `origin/main:README.md` (`55da012`):

Request (`POST /api/attempts/{id}/check`):

```json
{
  "lines": ["2x+3=11", "2x=14"],
  "language": "en"
}
```

Response:

```json
{
  "status": "incorrect",
  "firstWrongLine": 2,
  "category": "SIGN_ERROR",
  "hint": "What should you subtract from both sides?",
  "answerLocked": true,
  "explanation": "Removing +3 requires subtracting 3 from both sides, not adding it.",
  "verification": "symbolic"
}
```

## Security and fixture boundaries

- The backend owns step verification, meaningful attempt counting, access control, small-group suppression, and final answer reveal. Locked responses must omit the final answer. Never infer an unlock locally.
- Production builds (`import.meta.env.DEV === false` or `MODE !== 'fixtures'`) strip all fixture credentials and `/__fixtures` endpoints at build time and never silently fall back to fixtures on live API failure.
- Development fixtures live in `frontend/dev/` and are active only via explicit `vite --mode fixtures` (`npm run dev:fixtures`).
