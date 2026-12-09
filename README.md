# Incident Intelligence

Incident Intelligence is a local workspace for investigating major incidents. It connects a chronological timeline, immutable source evidence and operator decisions to the analysis that used them.

The first iteration ships a synthetic checkout scenario and deterministic mock analysis. The workspace persists incidents, evidence, status changes, snapshots and run history in SQLite. The console is in English.

## Run locally

Use Node.js 24 with npm, uv and Make. uv can install Python 3.13 when it is missing. On macOS, Homebrew provides both tools.

```bash
brew install node@24 uv
export PATH="$(brew --prefix node@24)/bin:$PATH"
```

In the repository directory:

```bash
make install build
make serve
```

Open [the workspace](http://127.0.0.1:3000) or [the API documentation](http://127.0.0.1:3000/docs). The first start creates the database and applies the initial schema. The mock runtime needs no account or API key. Both lockfiles pin the dependencies for future installs.

To develop with Vite's reload support, run `make dev-api` and `make dev-web` in separate terminals after `make install`.

### Docker Compose

```bash
cp .env.example .env
docker compose up --build
```

Compose binds the workspace to [port 3000](http://127.0.0.1:3000) and [API documentation to port 8000](http://127.0.0.1:8000/docs). SQLite lives in the `incident_data` named volume. See [the verification record](docs/progress.md) for environments tested.

## Walk through the demo

1. Choose **Launch demo** to start a fresh checkout incident from the synthetic fixture.
2. Select **Run analysis**. The inspector shows the run ID, captured evidence, worker phases and tool trace. Two mock roles produce competing hypotheses and proposed next steps.
3. Return to **Overview** and choose **Release next evidence**. Release through **Configuration** and start another run. Open a cited item such as `E-007` to see the immutable original. Earlier runs are still visible under **Runs** and marked **Outdated**.
4. To record a decision, select **Update status** and give a reason. The supported lifecycle goes through monitoring. Resolving requires selecting recovery evidence; the ten-minute observation arrives at the final simulation step.

Create a separate incident with **New incident** to try metadata editing, backdated timeline events, manual evidence or archiving. **Import JSON** on the Evidence view accepts an array:

```json
[
  {
    "type": "note",
    "service": "checkout-api",
    "source": "Synthetic operator",
    "summary": "Replica warmed",
    "content": "Synthetic inventory cache is at its expected size.",
    "occurred_at": "2026-01-15T10:00:00Z"
  }
]
```

The API stores UTC timestamps and the console displays local time. Evidence revisions point to the earlier original with `supersedes_id`.

## Architecture

```mermaid
flowchart LR
    Web["React console"] --> API["FastAPI /api/v1"]
    API --> DB[("SQLite")]
    DB --> Worker["Persisted queue + mock worker"]
    Worker --> Tools["Snapshot-scoped evidence tools"]
    Tools --> Validate["Validate findings and citations"]
    Validate --> DB
```

SQLite transactions atomically capture the data version and queue the run. The worker records tool calls and validates cited evidence IDs before it stores results. Run results never update the incident lifecycle. See [ADR 0001](docs/adr/0001-local-mock-runtime.md) for the runtime choices.

The native quickstart uses `.local/incidents.sqlite3`. Set `INCIDENT_DB` to choose another file. For a consistent backup use `sqlite3 .local/incidents.sqlite3 '.backup incidents-backup.sqlite3'`. To inspect a backup, stop the local server and start `make serve` with `INCIDENT_DB` set to the absolute path of a copy of the backup.

## Development checks

```bash
make lint typecheck test build
npm --prefix apps/web exec -- playwright install chromium
make e2e
```

Set `PLAYWRIGHT_CHANNEL=chrome` to use an installed Google Chrome for the browser checks. The browser suite opens an isolated database and loopback server on port 3100.

## Scope and next milestones

Keep the workspace on a private machine with synthetic data. This iteration stores proposals as analysis results and records operator status changes. The Action Board, RCA, exports, Grok integration and evaluation are tracked in [the backlog](docs/backlog.md). The full [requirements](docs/requirements.md) and [verification record](docs/progress.md) describe their scope and status.

Apache-2.0 is the proposed license, pending the owner's release decision. Report security issues as described in [SECURITY.md](SECURITY.md).
