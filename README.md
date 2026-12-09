# Incident Intelligence

> **Status: planning.** This repository contains the initial project README. No application, quickstart, evaluation results, or live Grok integration is available yet.

Incident Intelligence is a proposed local workspace for major IT incident response. It brings a timeline, supporting evidence, competing hypotheses, and human decisions into one place. The goal: a reviewer should be able to trace every recommendation to its evidence, see what is still uncertain, and know who owns the next decision.

## Planned workflow

1. Open a synthetic incident and inspect its timeline, impact, and evidence.
2. Run an analysis that cites both supporting and conflicting evidence. Missing evidence should stay visible rather than being filled in by the model.
3. Review proposed actions, record the human decision and owner, and prepare a status brief or a root cause analysis.

The first demo will use a synthetic checkout degradation case. The first implementation milestone is a local end-to-end slice: persistent incident data, a minimal console, a deterministic mock analysis, and tests for the core flow.

## Proposed architecture

- **Console:** React, TypeScript, and Vite.
- **API and storage:** Python, FastAPI, and SQLite.
- **Analysis:** a bounded workflow with read-only evidence tools. Start with a deterministic mock that requires no API key. A Grok adapter is planned; mock and live runs will be labeled separately.
- **Evaluation:** compare evidence grounding, uncertainty handling, and action safety against a single-agent baseline on the same fixtures.

## Scope and release

The MVP is a local, single-operator demo using synthetic data only. It will not connect to production systems, execute remediation, or send external notifications. A public release requires a verified quickstart, tests, a demo, and checks for secrets, licensing, and sensitive material.
