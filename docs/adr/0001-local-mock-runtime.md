# ADR 0001 · Single process and versioned SQLite schema

**Status:** accepted for iteration 1

The first slice runs FastAPI and one small queue worker in a process. Vite builds the React console as static assets that FastAPI serves from the same origin. Docker Compose maps loopback ports to that service. The development server proxies API requests to the local backend.

Use the standard library SQLite driver and a numbered migration instead of SQLAlchemy and Alembic for the first schema. Short explicit transactions make it easy to inspect the scope of each write. Writes that change an incident use an expected version. SQLite has WAL mode, foreign-key checks, a five-second busy timeout and partial unique indexes for the queue. An unfinished lease eventually becomes interrupted and queued jobs can be picked up on startup. A second worker will not claim a job while SQLite has a running lease.

The worker calls two deterministic mock roles. Each role receives the same frozen snapshot and the runtime enforces role-specific tool permissions, an overall call budget and a deadline at operation boundaries. The mock does not need a model server. A later network provider requires asynchronous timeout handling, usage accounting and an explicit live opt-in.

The first checkout fixture keeps its metadata and ordered releases in one validated JSON file. Evidence IDs are stable within each incident, and the same alias has the same content digest across demo launches. Scenario timestamps use an immutable anchor and relative offsets. The application stores no evaluation labels.

When schema changes are required, add a new explicit migration and test the upgrade from the previous data version. A separate worker process, framework migrations and service dependency fixtures can be introduced when a later milestone needs them.
