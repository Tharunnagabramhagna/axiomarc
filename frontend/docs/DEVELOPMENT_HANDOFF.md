# AxiomArc delivery log · 16 December 2026

Base `138c788`, `feat/frontend`. Phase 0 assets and local work preserved. Phases 1–4 authorized continuously. All changes remain under `frontend/` on `feat/frontend`. Permanent Git policy (updated by Tarun): commit locally with conventional messages after every verified phase or milestone after running checks; never commit secrets, `node_modules/`, `dist/`, `output/`, or temp artifacts; never merge, rebase, cherry-pick, rewrite history, force-push, or push without explicit approval. See `README.md` for run instructions.

## Git ancestry & integration findings

- Read-only inspection (`git show-ref`, `git ls-remote origin`, `git merge-base feat/frontend origin/main`, `git diff --stat 138c788..55da012`) verified that `feat/frontend` and `origin/main` **share a common root commit `138c788` (`first commit`)** — they are **not** unrelated histories.
- `origin/main` has one additional commit (`55da012`, `chore: initialize AxiomArc repository structure`) adding root `.gitignore`, updating root `README.md`, and adding `.gitkeep` placeholders in `backend/`, `database/`, `frontend/`, and `tests/`.
- `git ls-remote origin` confirms no `feat/backend`, `feat/database`, or `tutor-engine` branches exist on `origin` yet, and no service is running on `127.0.0.1:8000`.
- Integration note for Surya: merging `feat/frontend` into `integration/ps4` / `main` is a normal merge (not `--allow-unrelated-histories`); `frontend/.gitkeep` from `55da012` can be dropped during integration if no longer needed.

## Authoritative requirements coverage matrix

Verified against the official **Hack4Hack Buildathon 1.0 Finale — PS-4 ("The Tutor That Refuses to Give the Answer")** PDF (page 6, accessed 16 Dec 2026). The Technical Handoff PDF and Buildathon Team Plan PDF remain inaccessible in this environment.

| Requirement / Capability                                             | Status                             | Details                                                                                                                                                  |
| -------------------------------------------------------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bilingual UI & progress preservation (EN/HI)                         | Implemented & verified             | First-login language choice, `/profile` persistence, `Tools` switcher preserves tutor working                                                            |
| Photo upload (desktop) & camera + upload (mobile)                    | Implemented & verified             | File validation (`JPEG/PNG/WebP <= 8 MB`), preview, cancel safety; camera not physically tested on Android                                               |
| Problem & handwritten working extraction confirmation                | Fixture-tested only                | Explicit editable review + uncertain `<mark>` tokens (`Photo.tsx`); live `/api/tutor/extract` backend-dependent                                          |
| Step-by-step check & first incorrect line + reason                   | Fixture-tested / Backend-dependent | `Lines.tsx` highlights `firstWrongLine`, shows `explanation` + `category`; live `POST /api/attempts/{id}/check` wired for documented `incorrect` payload |
| Socratic hint ladder & backend-controlled answer reveal              | Fixture-tested / Backend-dependent | `Tutor.tsx` enforces `answerLocked`, never stores/unlocks answers locally; 3-attempt / hint-ladder rule enforced by backend                              |
| Save, resume, unsaved guard & concurrency safety                     | Fixture-tested / Backend-dependent | Optimistic `version`, `Unsaved` router blocker, save/submit protected against edit-abort version desync                                                  |
| Classrooms, codes, assignment drafts, preview & publish              | Fixture-tested / Backend-dependent | Manual creation/preview/publish verified; PDF/DOCX import honestly marked unavailable                                                                    |
| Separate Assignment vs Private Practice histories                    | Fixture-tested / Backend-dependent | `History.tsx` & `dev/study.ts` separate `mode=class` vs `mode=private`; live `/api/history` unimplemented                                                |
| Teacher misconception clustering & privacy suppression               | Fixture-tested / Backend-dependent | `Insights.tsx` renders distinct counts & `Suppressed` badge; Private Practice excluded                                                                   |
| PS-4 stretch goals (targeted question gen, jailbreak defense, voice) | Missing / Backend-scope            | Not part of approved frontend core scope                                                                                                                 |

## Phase 1–4 summary & milestone refinements

- **Baseline commit**: `d1cddb4` (`feat(frontend): establish verified AxiomArc frontend through phase 4`, 67 files).
- **Bundle optimization (`App.tsx`, `Workspace.tsx`)**: Moved `QueryClient` and `QueryClientProvider` from `App.tsx` into lazy-loaded `Workspace.tsx`, reducing the initial landing JS bundle (`dist/assets/index-*.js`) from `363.06 kB` (`115.36 kB` gzip) to `337.44 kB` (`107.95 kB` gzip).
- **Save/submit cancellation & category formatting (`Tutor.tsx`, `Lines.tsx`, `tests/tutor.spec.ts`)**:
  - Excluded `study.save` and `study.submit` from user-edit `AbortController` cancellation so in-flight mutations always synchronize `saved` and `version` with the server, preventing `409 Conflict` when editing during an active save while still skipping stale chained `check`/`reveal` calls. Added regression test in `tests/tutor.spec.ts`.
  - Added clean formatting in `Lines.tsx` for backend misconception `category` values beyond `SIGN_ERROR`.
- **Lighthouse audit (`vite preview` on `127.0.0.1:4180`, `/`)**:
  - Desktop: Performance `100`, Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 0.4 s`, `LCP 0.5 s`, `CLS 0`, `TBT 10 ms`, `SI 0.9 s`).
  - Mobile: Performance `99`, Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 1.6 s`, `LCP 1.9 s`, `CLS 0`, `TBT 10 ms`, `SI 1.9 s`).

## Physical Android smoke-test checklist

Run on a real Android device (Chrome) against deployed/tunneled `vite --mode fixtures` or connected backend:

1. **Sign-in**: Open `/sign-in`, verify soft keyboard opens cleanly, toggle password visibility, sign in with student account, verify no horizontal scroll.
2. **Language selection**: Complete first-login Hindi/English choice, reload tab, verify language and session persist.
3. **Camera capture**: On `/practice`, tap `Take Photo`, verify Android camera opens (`capture="environment"`), capture a handwritten problem, verify preview loads.
4. **Camera cancellation**: Tap `Take Photo`, press Android Back / Cancel in camera UI without taking a photo; verify existing typed working remains intact and no attempt/check request fires.
5. **Image upload**: Tap `Upload Image`, pick a gallery image; verify valid image opens review modal and invalid/oversized files show accessible alert.
6. **Extraction confirmation**: Run extraction, edit uncertain text, confirm; verify problem updates without wiping pre-existing working lines unless appended.
7. **Mathematical working**: Type multi-line Unicode math (`x²`, `−`, fractions/exponents), press Enter/Next to add lines, delete a line, verify comfortable touch targets (`>= 40px`) and zero clipping.
8. **Inline hints**: Trigger `Check steps` on an incorrect line; verify only `firstWrongLine` highlights with explanation and Socratic hint, and `Answer locked` stays disabled until backend unlocks.
9. **Save and resume**: Tap `Save`, navigate to `History`, tap `Resume`, verify saved lines and problem restore intact across theme and language switches.
10. **Assignment submission**: Join a class by code, open a published question, save and submit work; verify submission locks editing (`readOnly`) and appears in `Assignments` history (not `Private practice`).

## Outstanding backend blockers / next action

- Live FastAPI backend on port `8000` is unavailable; production sign-in remains intentionally disabled and fixture routes are stripped from `dist/`.
- **Next action**: Once `feat/backend` lands its OpenAPI schema / routes, verify payloads against `docs/API_CONTRACTS.md` and wire live transport adapters in `src/services/api/`.
