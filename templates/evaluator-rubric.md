# Evaluator Rubric — Tata Private AI Server & Document Assistant

Score every completed feature and milestone across the 5 dimensions below. **Passing threshold: every dimension must achieve Grade `B` or `A`.** Any `C` or `D` blocks feature sign-off.

## Dimension Grading Matrix (`A` / `B` / `C` / `D`)

| Dimension | Grade A (Exemplary) | Grade B (Passing) | Grade C (Needs Fix) | Grade D (Failing) |
| :--- | :--- | :--- | :--- | :--- |
| **1. Functional Correctness** | All requirements + adversarial edge cases (`401`, `429`, `503`, `D01` revocation, `D04` injection, `Decimal` rounding) pass deterministically. | Core behavior and primary edge cases pass without regressions. | Happy path works, but an assessment trap or edge case fails. | Feature crashes or violates specification. |
| **2. Architectural Compliance** | `make check-arch` passes 0 violations; strict process & secret isolation (`:8000` vs `:8001` vs browser); 100% air-gapped offline. | `make check-arch` passes; minor internal cleanup remaining. | Cross-layer import shortcut or hardcoded path coupling present. | Direct cloud call, external CDN, or leaked secret. |
| **3. UI & Design System Craft** | Matches `DESIGN.md` tokens 1:1, self-hosted Geist Sans/Mono `tabular-nums`, local `lucide:*` SVGs, full keyboard/focus states, passes `impeccable detect`. | Follows palette, typography, and offline rules with minor spacing polish needed. | Generic styling drift, missing interactive state, or inconsistent icon stroke. | Uses external CDN, emoji icons, or violates `DESIGN.md` bans. |
| **4. Test & Verification Evidence** | Multi-layer verification (`make verify-feature`) passes in order with real runtime side-effect assertions and recorded evidence. | Unit/integration tests pass with recorded command output. | Tests only mock trivial paths or skip runtime state checks. | Claimed done without executing verification commands. |
| **5. Documentation & Clean State** | `PROGRESS.md`, `DECISIONS.md`, `docs/quality-document.md`, and `session-handoff.md` updated in same atomic commit; `make clean-check` exits 0. | State files updated and workspace clean at clock-out. | Stale progress notes or minor untracked files left behind. | Dirty tree, debug artifacts, or broken startup path. |
