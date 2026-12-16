# AxiomArc delivery log · 16 December 2026

Base `138c788`, `feat/frontend`. Phase 0 assets and local work preserved. Phases 1–4 authorized continuously. All changes remain under `frontend/` on `feat/frontend`. Permanent Git policy (updated by Tarun): commit locally with conventional messages after every verified phase or milestone after running checks; never commit secrets, `node_modules/`, `dist/`, `output/`, or temp artifacts; never merge, rebase, cherry-pick, rewrite history, force-push, or push without explicit approval. See `README.md` for run instructions.

## Phase 1 · shell and authentication

Built public hero and audience navigation, responsive guarded workspaces, first language choice, preferences, cookie restoration, login errors, expiry, and sign-out. Added `src/app/Workspace.tsx`, `features/public/`, `i18n/`, `components/shared/`, `styles/system.css`, `services/api/`, `dev/fixtures.ts`, `tests/`, and Vite/Playwright config. `npm` added React Router 7.18.7, TanStack Query 5, Zod 4, Lucide React, Manrope, Noto Sans Devanagari, Playwright, axe-core, and Node types.

Rechecked PS-4, General chat decisions, `README.md`, and `origin/main:README.md` (`55da012`). Technical Handoff PDF and Team Plan PDF were not present in the workspace. No backend on port 8000 or other remote feature branches were present. Production probes `/api/me` while keeping sign-in disabled until backend session/login contracts are confirmed. Local Vite middleware uses synthetic accounts only, with no tokens in web storage.

## Phase 2 · tutor and progress

Built `src/features/tutor/`, `components/shared/Unsaved.tsx`, `services/api/study.ts` and `work.ts`, `dev/study.ts`, and `tests/tutor.spec.ts`. Editable Unicode maths preserves user syntax. Explicit save, pre-check persistence, optimistic version checking on the fixture service, unsaved navigation guard, stale response rejection, cancellation via `AbortController`, and separated history. Typed problems or confirmed image text only; desktop exposes Upload Image only, mobile exposes Take Photo + Upload Image. Deterministic linear and quadratic sample paths, simulated extraction, and server-side fixture hint sequence.

## Phase 3 · classroom, assignments, and insights

Completed and verified `src/features/classroom/` (`School.tsx`, `Assignments.tsx`, `Draft.tsx`, `Insights.tsx`, `school.css`) and `dev/school.ts`:

- Fixed `<label htmlFor>` association in `Insights.tsx` so screen readers and Playwright `getByLabel('Assignment', { exact: true })` resolve cleanly without concatenating `<option>` text.
- Verified teacher class creation, join code display/copy, manual draft creation/editing/preview/TXT export, honest PDF/DOCX unavailable notice, confirmation-gated publication, student join by code, published assignment opening in Tutor, save/submit, Assignment vs Private Practice history separation, and aggregate misconception insights with suppression and filtering.
- Added classroom boundary tests in `tests/classroom.spec.ts`: invalid class code rejection (`404` -> `'code'`), direct student navigation to unpublished draft URL denied (`403` -> `'denied'`), post-publish/post-submit duplicate guard, and Private Practice exclusion from Assignment history and Teacher insights.

## Phase 4 · production hardening, accessibility, and refinement

- **Visual & layout fixes**:
  - Added gap and `white-space: nowrap` separation to `.segments` (`For students` | `For teachers`) so desktop and narrow mobile (`320px`, `390px`) render cleanly without awkward wrapping.
  - Hardened `.skip` skip-to-content link so it stays visually clipped at `1px × 1px` until keyboard focus, then renders cleanly in the top-left without overlapping hero content at rest.
  - Fixed CSS selector bug in `system.css` where `input:not([type='radio'])` applied `width: 100%` to `input[type='checkbox']` in `Photo.tsx`.
  - Refined `SignIn` card hierarchy in `Workspace.tsx` (subtitle, structured demo card in fixture mode only, honest unavailable notice in production, centered password visibility toggle).
  - Refined `Tutor.tsx` & `tutor.css` (header status pill, compact inline loading state preventing layout shift, left-accented first-error card, icon on unsupported notice, styled answer-reveal card, `AbortController` signal propagation on `save`/`submit`/`example`, `staleTime: 0` + `['attempt']` invalidation on save/submit, and read-only hover suppression on submitted lines).
  - Refined `School.tsx` & `Insights.tsx` (structured overview stat chips, explicit `type="button"` across non-submit buttons, `Suppressed` badge).
- **Accessibility & responsive verification**:
  - Added `tests/hardening.spec.ts` using `@axe-core/playwright` (WCAG 2.1 A/AA): zero critical/serious violations across Landing (EN/HI, light/dark), Sign-in (light/dark), Student Tutor (light/dark), Student History, and Teacher Insights (light/dark).
  - Verified zero horizontal overflow (`scrollWidth <= innerWidth`) across `320px`, `390px`, `768px`, `1024px`, `1366px`, and `1440px` in English and Hindi.
  - Verified API failure surfaces explicit error alert without silent fixture fallback.
- **Production build & preview verification**:
  - Verified `dist/` contains zero occurrences of `learn-demo`, `student@example.test`, `teacher@example.test`, or `__fixtures`.
  - Verified `vite preview` (`127.0.0.1:4179`): no demo banner, demo credentials absent, sign-in honestly disabled, favicon `200`, brand images loaded (`complete: true`, `naturalWidth > 0`).
- **Checks**:
  - `npm run format:check`, `npm run typecheck`, `npm run lint`, `npm run build` all pass.
  - `npm test` (11 Playwright tests across `auth.spec.ts`, `tutor.spec.ts`, `classroom.spec.ts`, `hardening.spec.ts`) passes 11/11 in Chrome.

## Outstanding backend blockers / next action

- Live FastAPI backend on port `8000` is not present in this repository; all end-to-end tests ran against `vite --mode fixtures` (`/__fixtures/*`).
- Once backend contracts for auth (`/api/auth/login`, `/api/me`, `PATCH /api/me`), classes, assignments, OCR extract, attempt CRUD, reveal, submit, history, and insights are finalized, replace `scenario(...)` / `'unavailable'` guards in `src/services/api/` with typed live requests and integration tests.
