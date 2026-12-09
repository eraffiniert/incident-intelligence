# Iteration 1 · Local checkout workflow

The first slice covers the foundation, incident workspace and mock analysis portions of M0–M2. A local operator can launch the synthetic checkout case, release evidence, run diagnostic and coordination rules, inspect cited originals and return to previous snapshots. Manual incident, evidence and timeline changes persist together with an audit trail. The recovery gate requires an operator decision backed by evidence.

The first iteration uses a single process, a versioned SQLite schema and one validated fixture file. See [ADR 0001](adr/0001-local-mock-runtime.md). The full MVP acceptance criteria remain in [the requirements](requirements.md); stage exit criteria for later work are in [the backlog](backlog.md).

## Verification

Verified on macOS 27.2.1 (Apple Silicon), Node.js 24.24.0, Python 3.13.18 and uv 0.13.13.

| Command or check | Observed result |
|---|---|
| `make install` in a temporary directory with only the manifests and lockfiles | A fresh virtual environment and npm dependency tree installed from the local package caches. |
| `make lint typecheck test build` | Ruff, ESLint, mypy and TypeScript passed. All 13 API/worker tests passed, including persistence on restart, scoped evidence, idempotency, interruption, cancellation and call limits. Vite produced the production bundle. |
| `PLAYWRIGHT_CHANNEL=chrome make e2e` | All 3 browser tests passed. The checkout walkthrough includes replay, previous runs, citations and keyboard focus. Manual evidence renders as text. The layout fits 375, 768 and 1440 px, and axe reported no violations on the tested overview. |
| `make serve`, then `GET /api/v1/health` and `GET /` | The built workspace loaded on loopback. The health endpoint reported the database and worker ready. |
| `docker compose up --build` | Compose and CI YAML parsed locally. Docker was unavailable on the test Mac, so the container build and named-volume restart remain open. The GitHub Actions workflow is configured and awaits a hosted run. |

During verification the app-bundled Node.js runtime rejected Vite's native module because of macOS library validation. Building with the official Node.js distribution resolved it. Tests also caught unstable ordering when two evidence records shared timestamps; the queries now use a stable tie break. The browser test for combined filters uses the controls' accessible combobox names.

The live adapter, Action Board, RCA, exports, scenario reset, evaluation and release checks belong to later milestones. Iteration 1 uses only the deterministic mock provider.
