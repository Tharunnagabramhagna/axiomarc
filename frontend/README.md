# AxiomArc frontend

Phase 0 is a temporary brand and build check. The page shows the AxiomArc wordmark, a readiness message and a keyboard-accessible theme button. No account, network service or environment file is required.

## Run locally

From the repository root, use Node.js 22.13+ on the 22.x line or Node.js 24+ with npm.

```sh
cd frontend
npm ci
npm run dev
```

Open the local URL Vite prints. The initial theme follows the OS. Use the top-right button to switch themes until reload.

## Check changes

| Command                | Purpose                                                 |
| ---------------------- | ------------------------------------------------------- |
| `npm run typecheck`    | Check app and Vite configuration with strict TypeScript |
| `npm run lint`         | Run ESLint and fail on warnings                         |
| `npm run format:check` | Check formatting without edits                          |
| `npm run format`       | Apply Prettier                                          |
| `npm run build`        | Type-check and build into `dist/`                       |
| `npm run preview`      | Serve the latest build locally                          |

Check both themes at desktop and mobile widths. Tab to the theme button and use Enter or Space. Confirm the logo stays proportional and the tab icon resolves. No automated test suite exists yet.

## Continue development

Start with [the handoff](docs/DEVELOPMENT_HANDOFF.md) and [agent guidelines](AGENTS.md). See [architecture](docs/ARCHITECTURE.md), [brand assets](docs/BRAND_ASSETS.md) and [API status](docs/API_CONTRACTS.md) for scope and evidence.
