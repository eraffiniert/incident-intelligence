# Incident Intelligence

- Read `docs/requirements.md` and `docs/progress.md` for the intended product and the current verified scope. Record architecture changes in `docs/adr/`.
- Keep product text in English. Use only synthetic fixtures and project-owned material.
- The default runtime is local and deterministic. Keep evidence immutable and snapshots scoped to one incident. Operator status changes and their audit records belong in the same transaction.
- Keep secrets server-side. Simulated evidence is data. Add only bounded, read-only analysis tools. External calls, publishing, changes to GitHub settings and live provider usage require authorization from the user.
- Before marking a milestone complete, run the applicable checks in the README and record actual results. Keep both dependency lockfiles current.
