# AxiomArc delivery log · 16 December 2026

Base `138c788`, `feat/frontend`. Phase 0 assets and local work preserved. Phases 1–4 authorized continuously. All changes remain under `frontend/` on `feat/frontend`. Permanent Git policy (updated by Tarun): commit locally with conventional messages after every verified phase or milestone after running checks; never commit secrets, `node_modules/`, `dist/`, `output/`, or temp artifacts; never merge, rebase, cherry-pick, rewrite history, force-push, or push without explicit approval. See `README.md` for run instructions.

## Git ancestry & integration findings

- Read-only inspection (`git show-ref`, `git ls-remote origin`, `git merge-base feat/frontend origin/main`, `git diff --stat 138c788..55da012`) verified that `feat/frontend` and `origin/main` **share a common root commit `138c788` (`first commit`)** — they are **not** unrelated histories.
- `origin/main` has one additional commit (`55da012`, `chore: initialize AxiomArc repository structure`) adding root `.gitignore`, updating root `README.md`, and adding `.gitkeep` placeholders in `backend/`, `database/`, `frontend/`, and `tests/`.
- `git ls-remote origin` confirms no `feat/backend`, `feat/database`, or `tutor-engine` branches exist on `origin` yet, and no service is running on `127.0.0.1:8000`.
- Integration note for Surya: merging `feat/frontend` into `integration/ps4` / `main` is a normal merge (not `--allow-unrelated-histories`); `frontend/.gitkeep` from `55da012` can be dropped during integration if no longer needed.

## Authoritative requirements coverage matrix

Verified against the official **Hack4Hack Buildathon 1.0 Finale — PS-4 ("The Tutor That Refuses to Give the Answer")** PDF (page 6) and the **Buildathon 1.0 / Stark Visions / PS-4 Engineering Handoff & Team Plan** PDF (pages 1–3, accessed 16 Dec 2026).

| Requirement / Capability                                             | Status                             | Details                                                                                                                                                  |
| -------------------------------------------------------------------- | ---------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Bilingual UI & progress preservation (EN/HI)                         | Implemented & verified             | First-login language choice, `/profile` persistence, `Tools` switcher preserves tutor working                                                            |
| Photo upload (desktop) & camera + upload (mobile)                    | Implemented & verified             | File validation (`JPEG/PNG/WebP <= 8 MB`), preview, cancel safety; camera not physically tested on Android                                               |
| Problem & handwritten working extraction confirmation                | Fixture-tested only                | Explicit editable review + uncertain `<mark>` tokens (`Photo.tsx`); live `/api/tutor/extract` backend-dependent                                          |
| Step-by-step check & first incorrect line + reason                   | Fixture-tested / Backend-dependent | `Lines.tsx` highlights `firstWrongLine`, shows `explanation` + `category`; live `POST /api/attempts/{id}/check` wired for documented `incorrect` payload |
| Supported topics/transforms disclosure                               | Implemented & verified             | `Tutor.tsx` displays scope disclosure in both fixture mode (`Linear` and `Quadratic` samples) and live mode (`unsupported steps are marked unverified`)  |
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

## Physical Android testing instructions (LAN & secure-context notes)

Do **not** expose the local dev server publicly; use a trusted local Wi-Fi network or USB `adb reverse` only.

### Option A — Trusted local Wi-Fi (LAN)

1. Find the laptop's local IPv4 address on the trusted Wi-Fi (`ipconfig` in PowerShell, e.g. `192.168.1.42`).
2. Start the frontend from `C:\AxiomArc\frontend`:
   - Fixture mode (frontend-only review): `npx vite --mode fixtures --host 0.0.0.0 --port 5174 --strictPort`
   - With local FastAPI backend on port `8000`: `npx vite --host 0.0.0.0 --port 5173 --strictPort` (keeps `/api` proxied to `http://127.0.0.1:8000`).
3. Allow inbound TCP on the chosen port (`5174` or `5173`) in Windows Defender Firewall for the Private network profile if prompted.
4. On the Android phone (same trusted Wi-Fi), open Chrome to `http://<LAPTOP-IP>:5174` (or `:5173`).

### Option B — USB `adb reverse` (recommended for full Secure Context)

1. Enable USB debugging on Android and connect via USB.
2. Run `adb reverse tcp:5174 tcp:5174` (or `tcp:5173 tcp:5173`).
3. Start `npm run dev:fixtures` (or `npm run dev`), then open `http://127.0.0.1:5174` in Android Chrome.

### Camera & HTTPS / Secure-Context behavior

- **Camera capture (`<input type="file" accept="image/jpeg,image/png,image/webp" capture="environment">`)**: Uses the Android OS file/camera intent rather than `navigator.mediaDevices.getUserMedia()`, so native camera capture works on **both** `http://<LAN-IP>` and HTTPS/localhost (`http://127.0.0.1`). Any future switch to live WebRTC (`getUserMedia()`) would strictly require HTTPS or `localhost`.
- **UUID generation (`randomId()`)**: Plain-HTTP LAN origins (`http://<LAN-IP>`) are non-secure contexts where `crypto.randomUUID()` is `undefined`. `src/services/api/http.ts` provides `randomId()` using `crypto.getRandomValues()` fallback so `Tutor` and `Assignments` work on both LAN HTTP and HTTPS/localhost.
- **Clipboard (`navigator.clipboard.writeText`)**: Restricted to Secure Contexts (`https://` or `http://127.0.0.1`). Over plain-HTTP LAN, `Copy code` in `School.tsx` falls back to `"Select the code to copy manually."`; use Option B (`adb reverse`) or HTTPS when testing one-tap clipboard copy.

### Physical Android smoke-test checklist

Run on a real Android device (Chrome) against `vite --mode fixtures` or a connected backend:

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

## Phase 5 · Flagship Design System & Collapsible Workspace Shell

- Updated `src/styles/globals.css` and `src/styles/system.css` with refined light/dark surface hierarchy, elevation, motion tokens, accessible `--text-muted` contrast (`#57627f`), `.badge`, `.empty-state`, `.skeleton`, and `.page-header` primitives.
- Added `Skeleton`, `EmptyState`, and `PageHeader` in `src/components/shared/States.tsx`.
- Built ChatGPT-inspired `Shell` (`src/components/shared/Shell.tsx` + `shell.css`) with:
  - Collapsible desktop sidebar (`268px` expanded / `72px` collapsed, persisted in `localStorage` under `axiomarc.sidebar`) with `New practice` / `Assignments` CTA, role-specific navigation, collapsed tooltips, separated recent Private Practice & Assignment lists for students, class quick-links for teachers, profile footer, and sign-out.
  - Contextual sticky topbar (`app-topbar`) displaying current page context, language switcher, theme switch, and profile button.
  - Accessible mobile slide-out drawer (`<= 900px`) with backdrop, `Escape` key handler, body scroll lock, focus return, and auto-close on navigation.
- Added Phase 5 regression coverage in `tests/hardening.spec.ts` (`13 / 13` Playwright tests passing).

## Phase 6 · Flagship Landing, Cinematic Onboarding & Role-Separated Auth

- Redesigned `src/features/public/Landing.tsx` (+ `landing.css`) preserving `steps.svg` and `Understand every step.`, adding interactive `Quadratic`/`Linear` first-wrong-step preview with bilingual Socratic hint toggle, Teacher insights preview (`Suppressed` indicator), and prominent `/get-started` CTA without fabricated stats or claims.
- Built `/get-started` (`src/features/public/GetStarted.tsx` + `onboarding.css`) with a lightweight ~2.1s SVG+CSS intro sequence (brand mark, drawing arc, ascending steps, numbered working, line 3 error highlight, Socratic hint pill), `Skip intro`, `prefers-reduced-motion` skip, returning-session skip (`sessionStorage`), and Student/Teacher role selection cards.
- Built split-screen Student/Teacher auth (`src/app/Auth.tsx` + `auth.css`) supporting `/student/sign-in`, `/student/sign-up`, `/teacher/sign-in`, `/teacher/sign-up`, and `/sign-in` compatibility with floating Sign-in/Create-account tabs, honest backend-unavailable registration state, fixture-only demo credentials, and server-authoritative role routing.
- Refined first-login language onboarding card in `src/app/Workspace.tsx`.
- Verified `14 / 14` Playwright tests (including axe-core scans across `/get-started`, `/student/sign-in`, `/student/sign-up`) and clean production build.

## Phase 7 · Next-Generation Student Learning Experience

- Built dedicated `StudentOverview` (`src/features/tutor/StudentOverview.tsx`) on `/student` with personalized greeting, `Start practice` and `Join class` actions, `Continue learning` recent saved work (real `study.history` queries, zero fabricated streaks/analytics), `Class assignments` quick launch, and privacy guidance.
- Redesigned `Tutor` (`src/features/tutor/Tutor.tsx` + `tutor.css`) into a focused composer workspace (`tutor-canvas`) with:
  - Clear empty-state prompt (replaced equation-like placeholder with descriptive instruction).
  - Compact math symbol toolbar (`²`, `³`, `√`, `±`, `−`, `×`, `÷`, `=`, `≠`, `≤`, `≥`, `π`, `θ`, `(`, `)`) inserting at cursor position while preserving input focus.
  - Explicit inline explanation whenever `Check steps` is disabled (unconfirmed problem or blank step lines).
  - Calm locked-answer explanation note reinforcing the backend-authoritative Socratic policy.
- Enhanced `History` (`src/features/tutor/History.tsx`) with separated `Private practice` / `Assignments` tabs, problem search filter, `EmptyState` views, and status badges.
- Added Phase 7 regression test in `tests/tutor.spec.ts` (`15 / 15` Playwright tests passing).

## Phase 8 · Interactive Teacher Studio & Misconception Analytics

- Built dedicated `TeacherOverview` (`src/features/classroom/TeacherOverview.tsx`) on `/teacher` with personalized greeting, `Create class` and `New assignment` quick actions, class summary cards with join codes, real misconception snapshot, and privacy boundary callout.
- Enhanced `Draft` (`src/features/classroom/Draft.tsx`) with class selector for multi-class teachers and a dedicated PDF/DOCX import dropzone that validates file type/size (`<= 10 MB`) and honestly states unavailability until `/api/assignments/import` connects.
- Enhanced `Insights` (`src/features/classroom/Insights.tsx`) with `Categories shown` and `Suppressed groups` summary chips, empty state, and accessible horizontal bar table.
- Added `EmptyState` and `Skeleton` states across `School.tsx` and `Assignments.tsx`; removed dead `Overview` code from `School.tsx`.
- Expanded `tests/classroom.spec.ts` to verify Teacher Overview and honest PDF import rejection (`15 / 15` Playwright tests passing).

## Phase 9 · Quality, Integration Audit & Release Verification

- **Remote integration audit (non-destructive)**: Fetched `origin/feat/backend` (`628451f`) and `origin/feat/database` (`54d0950`). Documented actual implemented backend routes (`/api/health`, `/api/tutor/extract`, `/api/attempts`, `/api/attempts/{id}/confirm`, `/api/attempts/{id}/check`, `/api/attempts/{id}/reveal`, `/api/attempts/{id}/submit`, `/api/history`, `/api/classes/{id}/insights`) and 8 confirmed schema/route discrepancies in `docs/API_CONTRACTS.md`. Updated `src/services/api/study.ts` Zod decoder (`liveCheck`) to handle backend `unverified` -> `unsupported` normalization alongside fixture shapes.
- **Accessibility & responsive verification**: Extended `tests/hardening.spec.ts` to run `@axe-core/playwright` across `/`, `/get-started`, `/student/sign-in`, `/student/sign-up`, `/student`, `/tutor`, `/classes`, `/history`, `/teacher`, `/assignments`, `/insights`, and `/profile` in light and dark themes (`0` critical/serious violations), plus a `320px`, `390px`, `768px`, `1024px`, `1366px`, `1440px` overflow sweep, reduced-motion `/get-started` skip, and dark + Hindi mobile captures (`phase9-teacher-390-dark.png`, `phase9-teacher-390-hi-dark.png`).
- **Performance & CSS polish**: Removed mixed Devanagari characters from English landing strings in `src/features/public/Landing.tsx` so English visitors download only `Manrope` (`1` webfont instead of `2`, trimming eager Hindi font overhead), and updated `body` wrapping in `src/styles/system.css` to `overflow-wrap: break-word`.
- **Lighthouse production preview audit (`vite preview`)**:
  - Desktop (`p9d-desktop.json`): Performance `75`, Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 0.4 s`, `LCP 0.5 s`, `CLS 0.001`, `TBT 600 ms`, `SI 1.3 s`).
  - Mobile (`p9d-mobile.json`): Performance `73`, Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 1.7 s`, `LCP 1.9 s`, `CLS 0.004`, `TBT 1,440 ms`, `SI 2.9 s`).
- **Production build & verification**: `npm run format:check`, `npm run typecheck`, `npm run lint`, `npm run build` (`dist/assets/index-*.js` `347.83 kB` / `110.85 kB` gzip; `Workspace-*.js` `153.47 kB` / `43.89 kB` gzip), and `npm test` (`16 / 16` Playwright tests) all passed cleanly. Verified `dist/` contains zero fixture credential strings or `/__fixtures` routes.
- **Physical Android testing**: **Not verified on physical hardware** (Playwright mobile viewports and emulation only). Physical Android camera capture and LAN testing remain pending manual device execution.

## Phase 10 · Genuine Conversational Tutor Workspace

- **Shell & top-clipping fix (`App.tsx`, `globals.css`, `Shell.tsx`, `shell.css`, `Workspace.tsx`)**: Replaced sticky topbar + `100dvh` window-scroll layout with `.app-root:has(.app-shell)` viewport lock (`height: 100dvh; overflow: hidden`) so `.demo-bar` and `.app-topbar` sit cleanly in flex flow above `.workspace-main` — eliminating top heading clipping. Added `layout="conversation"` mode supporting `/practice` and `/tutor`, plus active `?resume=` sidebar indicator.
- **Conversational tutor & composer (`Tutor.tsx`, `Lines.tsx`, `Photo.tsx`, `tutor.css`)**:
  - Replaced stacked Problem / Your Working cards with an independently scrollable learning conversation thread (`tutor-thread`) + persistent bottom composer (`tutor-composer-dock`).
  - Added personalized empty conversation state (`Welcome back, {name}`, `What are we learning today?`, animated brand mark halo, interactive starter chips, and compact resume pill).
  - Built an interactive circular `+` attachment menu popover (`Upload Image` on desktop; `Take Photo` + `Upload Image` on mobile; animated entry, keyboard Arrow/Escape handling, outside-click dismissal) preserving explicit extraction confirmation and camera cancellation safety.
  - Added auto-expanding multiline step/problem composer (`Enter` adds step / confirms problem, `Shift+Enter` newline), cursor-preserving math symbol toolbar, `Scroll to latest` control, and inline AxiomArc avatar tutor responses without inventing client-side verification or reveal bypasses.
- Verified `format:check`, `typecheck`, `lint`, `build`, and `16 / 16` Playwright tests passing.

## Phase 11 · Advanced Motion Design & Flagship Visual Refinement

- **Motion system (`globals.css`, `system.css`, `shell.css`)**: Added `--duration-cinematic` (`640ms`) and `--ease-spring` tokens alongside native compositor-friendly animations (`dialogIn`, `fadeOverlay`, `slideDrawer`, `statusPulse`) with complete `@media (prefers-reduced-motion: reduce)` parity.
- **Cinematic Get Started (`GetStarted.tsx`, `onboarding.css`)**: Upgraded the `/get-started` onboarding stage (~2.6s sequence) with radial atmospheric depth, glowing trajectory arc (`#introArcGrad`) + tracker node (`intro-dot`), equation prompt pill morphing into 3 structured lines, line 3 error emphasis, Socratic hint reveal, `Skip intro`, `Replay intro`, and staggered Student/Teacher pathway cards.
- **Auth refinement (`auth.css`)**: Added soft atmospheric radial wash, elevated `.auth-card`, focus glow rings, and smooth tab-panel crossfade (`#auth-panel`).
- Verified `format:check`, `typecheck`, `lint`, `build`, and `16 / 16` Playwright tests passing.

## Phase 12 · Performance Recovery & Final UX Verification

- **Measured Chrome trace & Lighthouse diagnosis (`p12-before-*` -> `p12-after-*`)**:
  - Profiled `vite preview` (`127.0.0.1:4181`) via Chromium `Tracing` CDP & Lighthouse: isolated `Style & Layout` long tasks (`517.9 ms` desktop / `1,800.9 ms` mobile) triggered by initial layout of off-screen landing sections, `text-wrap: pretty`, `:lang(hi)` tree matching, and `:has(.app-shell)` root invalidation.
  - Replaced root `:has(.app-shell)` with scoped `html.workspace-locked` in `Shell.tsx` / `globals.css`, switched `system.css` Hindi selector to `html[lang='hi'] :where(...)`, removed `text-wrap: pretty`, and added `content-visibility: auto` on `.preview-band` and `.how` in `landing.css`.
  - **Lighthouse Desktop (`p12-after-desktop.json`)**: Performance `78` (`+3` vs Phase 9), Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 0.4 s`, `LCP 0.5 s`, `CLS 0.001`, `TBT 490 ms`, `SI 1.2 s`).
  - **Lighthouse Mobile (`p12-after-mobile.json`)**: Performance `75`, Accessibility `100`, Best Practices `100`, SEO `92` (`FCP 1.7 s`, `LCP 1.9 s`, `CLS 0.004`, `TBT 1,160 ms` — improved by `420 ms` vs before-measurement, `SI 2.7 s`). Remaining main-thread `Unattributable` work stems from DirectWrite Windows variable-font shaping (`Manrope Variable`) + headless CPU load; preserved all accessibility and visual fidelity rather than removing webfonts.
- **Full responsive, `/tutor`, reduced-motion & `dist/` safety audit**:
  - Verified `format:check`, `typecheck`, `lint`, `build`, `dist/` fixture scan (`0` matches for `learn-demo`, fixture emails, or `/__fixtures`), and all `18 / 18` Playwright tests passing.

## Phase 13 · Read-Only Cross-Branch Compatibility Audit

- **Strict non-integration compliance**: Remained on `feat/frontend` inside `frontend/`. Ran `git ls-remote origin`, `git fetch origin`, `git ls-tree`, and `git show` non-destructively against `origin/feat/backend` (`c65367e`, updated since Phase 9) and `origin/feat/database` (`54d0950`); zero code copied, zero branches merged, zero live integration performed.
- **Key three-way findings recorded in `docs/API_CONTRACTS.md`**:
  - `origin/feat/backend` (`c65367e`) still implements `/api/health`, `/api/tutor/extract`, `/api/attempts*`, `/api/history`, and `/api/classes/{id}/insights` in memory with placeholder `X-User-Id` / `X-User-Role` headers (auth, `/api/me`, classes, assignments, and PDF import remain absent).
  - `origin/feat/database` (`54d0950`) models `User` (lacking `name` & `language`), `Session`, `Class`, `Membership`, `Assignment`, `Question`, `Attempt` (integer PK, `mode IN ('assignment', 'private')`, `status IN ('draft', 'submitted', 'completed')`), and `StepCheck`, leaving concrete `int` vs `uuid` ID, `'assignment'` vs `'class'` mode, and `HAVING` suppression vs `suppressed: true` placeholder mismatches for backend-database integration.
- **Physical Android status**: Remains **not tested on physical hardware** (emulation and responsive suites only).

## Phase 14 · Final Frontend Acceptance, Verification & Git Checkpoint

- **Final bounded performance & contrast fixes**:
  - Ran 3 comparable Lighthouse trials per device on `vite preview` (`127.0.0.1:4181/`):
    - **Desktop median** (`p14-d-1..3.json`): Performance `77` (range `75–80`), Accessibility `100`, Best Practices `100`, SEO `92`, `FCP 421 ms`, `LCP 452 ms` (`< 2.5 s`), `CLS 0.0007` (`< 0.1`), `SI 1,208 ms`, `TBT 540 ms`.
    - **Mobile median** (`p14-m-1..3.json`): Performance `74` (range `72–76`), Accessibility `100`, Best Practices `100`, SEO `92`, `FCP 1,705 ms`, `LCP 1,947 ms` (`< 2.5 s`), `CLS 0.0037` (`< 0.1`), `SI 2,648 ms`, `TBT 1,182 ms`.
    - Controlled `/sign-in` baseline (`p14-signin-d.json`, `p14-signin-after.json`) still showed `Unattributable: 410 ms` (`TBT 372 ms`), confirming remaining TBT above `200 ms` reflects Windows headless/DirectWrite variable-font & workstation overhead rather than JS execution (`~90 ms` desktop).
  - Fixed a WCAG 2.1 AA contrast defect (`4.26:1` → `>= 4.5:1`) on `.notice.error .link` (`Retry` button inside dark-mode alerts) in `src/styles/system.css` (`color: inherit`), lifting `/sign-in` Lighthouse accessibility from `97` → `100`.
- **Expanded regression assertions**: Added assertions in `tests/auth.spec.ts`, `tests/tutor.spec.ts`, and `tests/hardening.spec.ts` for `/get-started` returning-session intro skip, composer `Remove attachment` safety, confirming `Enter` step additions never fire silent check/save calls, and `Scroll to latest` button behavior on long threads.
- **Reproducible build, security & dependency audit**:
  - `npm ci` succeeded cleanly from `package-lock.json`; `npm audit` reported `0` vulnerabilities.
  - `npm run format:check`, `npm run typecheck`, `npm run lint`, `npm run build`, `dist/` scan (`0` matches for fixture credentials, `/__fixtures`, or client secrets), and `npm test` (`18 / 18` Playwright tests) all passed cleanly.
- **Fixture startup vs production behavior**:
  - **Fixture review mode**: Run `npx vite --mode fixtures --host 127.0.0.1 --port 5174 --strictPort` (or `--host 0.0.0.0` on trusted Wi-Fi / `adb reverse`) inside `frontend/`. Uses opt-in synthetic fixtures only.
  - **Production build (`npm run build` / `vite preview`)**: Strips all `/__fixtures` routes and demo credentials cleanly, keeps unimplemented auth/registration/PDF import/reveal states disabled with honest notices, and never silently falls back to fixtures.
- **Cross-branch & physical Android status**:
  - Non-destructive `git fetch origin` confirmed `origin/feat/backend` (`c65367e`) and `origin/feat/database` (`54d0950`) unchanged since Phase 13; dependencies remain as logged in `docs/API_CONTRACTS.md` (backend auth/cookie sessions, DB `User.name`/`language`, classroom/assignment endpoints, and `Attempt` schema alignment).
  - **Physical Android testing**: **Not verified on physical hardware** (emulation and responsive width suites only).

## Outstanding backend blockers / next action

- Live integration remains blocked outside frontend scope on `feat/backend` + `feat/database` auth (`HttpOnly` cookies + `/api/me`), classroom/assignment routes, and resolving the cross-branch schema mismatches documented in `docs/API_CONTRACTS.md`.
- **Next action**: Manual fixture acceptance & physical Android hardware check by Tarun (`http://127.0.0.1:5174` / LAN), explicit push approval when ready, and backend/database alignment before future live integration.
