# Frontend architecture

## Implemented in Phase 0

Vite serves `index.html`. `src/main.tsx` mounts React in Strict Mode. `src/app/App.tsx` owns the temporary check screen and its local theme choice. `BrandLogo` is a presentational component. Vite fingerprints imported images, while `public/icons/` keeps stable browser URLs. Only React and React DOM are runtime dependencies.

Tailwind uses its Vite plugin and scans `src/`. The provisional tokens in `src/styles/globals.css` cover canvas, surfaces, text, borders, brand, accessible foreground accents, feedback, typography, spacing, radii, shadows, focus and motion. Use the stronger light-theme accent for small text. The theme button has a visible keyboard ring. Reduced motion disables the color transition.

## Add as needed

Keep providers, router and layouts under `app/`. Place reusable primitives in `components/ui/` and cross-feature components in `components/shared/`. Auth, tutor, classroom, assignments, history, analytics and profile each belong under `features/` when approved. Keep local logic with its feature. Extract hooks, helpers, types or config only when shared. Reserve `services/api/` for transport and `services/fixtures/` for explicit development data. Use `i18n/locales/en/` and `hi/` for translations. Keep frontend test infrastructure in `frontend/tests/` when needed.

Defer React Router, TanStack Query, Zod, React Hook Form, i18next, shadcn/ui, Lucide React, Motion, KaTeX, Recharts, Vitest and Playwright until their features or suites need them.

## Future constraints

These requirements describe future work. No corresponding workflows ship in Phase 0.

- Support Class 9–12 and JEE maths and physics, handwritten or typed working, and editable numbered lines. The checker must verify symbolically or numerically and identify the first incorrect line and reason. Show the actual checker result.
- Use Socratic questions and hints. PS-4 permits reveal after at least three attempts or an explicit request following a hint ladder. Only the backend evaluates eligibility, permissions and reveal. Never infer an unlock locally.
- Switching English and Hindi must preserve work and progress.
- Offer Upload Image on desktop. Offer Take Photo and Upload Image on mobile. Require confirmation or correction of extracted text. Camera cancellation must neither submit nor flag an attempt.
- Keep Assignment and Private Practice histories separate. Build manual assignment creation before PDF/Word import.
- Teacher views group class misconceptions with counts. Enforce backend authorization and respect privacy boundaries.
- Follow [API and fixture policies](API_CONTRACTS.md) for every integration.
