# Sprint Contract Template

Use this pre-feature contract before implementing complex or cross-component features (`F01`–`F13`).

## Sprint Overview

- **Feature ID:** `F__`
- **Feature Name:** `<short title from feature_list.json>`
- **Dependencies Verified Passing:** `<list upstream feature IDs>`

## Scope

### In Scope
- `<specific deliverable 1>`
- `<specific deliverable 2>`

### Out of Scope (Exclusions)
- `<explicitly excluded behavior belonging to downstream features>`

## Architectural & Design Invariants
- Complies with `src/ARCHITECTURE.md` and passes `make check-arch` (0 violations).
- If touching `frontend/`, follows `DESIGN.md` tokens (*The Audited Ledger Console*), local `.woff2` Geist Sans/Mono (`tabular-nums`), and local `better-icons` `lucide:*` SVGs (`0% CDN`).
- Preserves offline operation (`HF_HUB_OFFLINE=1`, zero external network calls).

## Acceptance Criteria (Definition of Done)
1. Layer 1 (Static & Architecture) passes cleanly.
2. Layer 2 (Unit / Service runtime behavior & edge cases) passes with real assertions.
3. Layer 3 (Cross-process E2E, when crossing boundaries) passes cleanly.
4. `make verify-feature F=F__` transitions feature to `passing` with recorded commit/timestamp evidence.
