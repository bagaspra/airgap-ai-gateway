# AGENTS.md — Tata Private AI Server & Document Assistant

## Overview
This project is an air-gapped, on-premise **Private AI Server (`:8000`) and Office Document Assistant (`:8001`)** built for the AI Systems Engineer technical assessment at PT Tata Bisnis Solusi. Read this router first; detailed specs live in [Architecture](docs/architecture.md), [Module Boundaries](src/ARCHITECTURE.md), [Product Truth](PRODUCT.md), [Design System](DESIGN.md), and [Quality Document](docs/quality-document.md).

## State & System-of-Record Files
- `PROGRESS.md` (`progress.md`) — Current commit hash, verification status, active objective, and next steps.
- `feature_list.json` — Feature state machine (`not_started` → `active` → `passing`) with 3-layer verification and evidence.
- `DECISIONS.md` — Architectural Decision Records (ADRs) explaining non-obvious design trade-offs.
- `session-handoff.md` — Structured cross-session handoff notes, touched files, and blockers.
- `docs/quality-document.md` — Module health grades (`A`/`B`/`C`/`D`) updated at session exit.

## Startup Workflow (Clock-In Routine)
1. **Before writing code (session start / clock-in):** Read `PROGRESS.md`, `session-handoff.md`, and `feature_list.json`.
2. Record session start via `make session-start` (`bash scripts/session-trace.sh start`).
3. Run `./init.sh` or `make check` to confirm a clean, green baseline before touching any source files.
4. Consult `DESIGN.md` and `PRODUCT.md` before modifying any UI surface under `frontend/`.

## Scope & Feature List Rules (WIP=1)
- **One feature at a time (`WIP=1`):** Only one feature in `feature_list.json` may have `state="active"` at a time. Activate it with `make activate-feature F=<id>` (`bash scripts/activate-feature.sh <id>`), which refuses if another feature is active or a dependency is not `passing`.
- **Stay in scope:** Implement only what the active feature specifies and its `dependencies` allow.
- **Granularity:** Each feature must be completable in one session; split oversized work before coding.
- **State machine (`not_started` → `active` → `passing`):** No skipping states. Never edit `state` by hand — `make verify-feature F=<id>` (`bash scripts/verify-feature.sh <id>`) only accepts an `active` feature, runs its layers in order, and records evidence. Rules live in `scripts/feature_state.py`; `state` and `layers` are the only status/verification fields.

## Hard Constraints (MUST / MUST NOT)
- **MUST NOT** call external AI APIs or load external CDNs (`fonts.googleapis.com`, `api.iconify.design`, `unpkg`). `# why: live interview runs 100% offline with Wi-Fi disabled (Bagian 1 & 4)`
- **MUST NOT** store raw client API keys in `config/api_keys.yaml`, log prompt/response bodies in `logs/gateway_audit.jsonl`, or ship `app_dokumen` keys to browser bundles. `# why: client document confidentiality & security audit boundary`
- **MUST NOT** use LLMs to compute indicator achievements (`I1`–`I5`); `src/assistant/calculator.py` MUST use pure Python `Decimal` rules from `config/indicator_rules.yaml`. `# source: Soal Bagian 2 — hitung capaian dengan kode, bukan oleh model`
- **MUST NOT** import `src.gateway` inside `src.assistant` or call `llama-server` (`:8081`/`:8082`) directly from `:8001`; `:8001` MUST call `:8000` over HTTP with its Bearer key. `# why: enforces multi-app gateway boundary`
- **MUST** use commercial-safe models (`Qwen3-4B-Instruct-2507` Apache-2.0, `bge-m3` MIT) and follow `DESIGN.md` tokens + `better-icons` `lucide:*` SVGs (no emoji icons). `# source: ADR-001 & DESIGN.md`
- **MUST** update docs in the same commit as code changes — no stale documentation. `# why: ACID consistency across sessions`
- **MUST** keep commits atomic: one logical operation per commit, leaving the repo in a consistent state (`make check` exits 0) and writing commit messages that explain WHY, not just what changed. `# why: rollback safety`

## Architecture Boundaries
- Layer boundaries in [src/ARCHITECTURE.md](src/ARCHITECTURE.md) are enforced by `make check-arch` (`bash scripts/check-arch.sh`), reading `.harness/arch-rules.json` (`WHAT` / `WHY` / `FIX` diagnostics).
- **Review-to-automation promotion:** Every new error category caught in code review becomes an automated rule in `.harness/arch-rules.json`.
- **Cross-component rule:** Layer 3 (`make e2e`) is required whenever changes cross component boundaries (`gateway` ↔ `assistant` ↔ `api_tiruan` ↔ `frontend`).

## Verification Commands & Definition of Done
The repository is in a consistent state when `make check` and `./init.sh` exit 0.
- `./init.sh` — Fast bootstrap & harness integrity gate.
- `make check` — Full verification pipeline (`check-arch` + lint/compile + `pytest`).
- `make test` — Unit & integration test suite (`pytest`).
- `make e2e` — Cross-process end-to-end verification (`pytest tests/e2e`).
- `make verify-feature F=<id>` — Multi-layer feature gate with repair guidance.
- `make clean-check` — Idempotent 5-dimension clean-state check (`scripts/clean-state-check.sh`).
- `make vcr` — Prints Verification Completion Ratio (`passing / activated`).

### Three-Layer Verification Model (Definition of Done)
A task is done only when runtime evidence passes across all applicable layers — never when code is merely written:
1. **Layer 1 (Syntax & Static):** Python bytecode/ruff, TypeScript/Vite build, and `make check-arch` pass.
2. **Layer 2 (Runtime Behavior):** Unit/service tests verify app startup reaches ready state, side effects (SQLite Outbox writes, JSONL audit file operations) are accurate, and edge cases (`401`, `503`, `D01`, `D04`) pass.
3. **Layer 3 (System Confirmation / E2E):** End-to-end verification confirms multi-process offline flow and zero leftover debug artifacts.
- **Ordering rule:** Must pass in order — do not proceed to Layer N+1 if Layer N fails.

## Observability & Sprint Evaluation
- Before complex features, scope acceptance criteria using `templates/sprint-contract.md`.
- Collect runtime trace signals via `scripts/session-trace.sh` (`make session-start` / `make session-end`).
- Score completed milestones against `templates/evaluator-rubric.md` — every dimension must reach grade `A` or `B` (passing threshold).

## Tools & Permissions
- Scoped agent tool permissions live in `.claude/settings.json`. Use `better-icons` CLI (`npx better-icons get lucide:<name>`) at build time only to vendor local SVGs, and `impeccable` scripts for UI design checks.

## End of Session (Clock-Out & Clean State Protocol)
1. **Context anxiety guard:** If running low on context, do NOT rush or skip verification — stop cleanly, record exact state in `PROGRESS.md`, and commit a restartable checkpoint.
2. **Dual-mode cleanup:** Run immediate cleanup at every session end (remove debug artifacts, temp files, orphan processes) plus a periodic full-system sweep (`make clean-check` & `templates/clean-state-checklist.md`) for structural drift.
3. **Before ending / closing session (clock-out):**
   - Run `make check` and `make clean-check` (must exit 0).
   - Update `docs/quality-document.md` (`A`/`B`/`C`/`D` module grades), `PROGRESS.md`, and `session-handoff.md`.
   - Run `make session-end` and create an atomic commit so the repository remains cleanly restartable.
