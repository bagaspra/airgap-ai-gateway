# Clean State Checklist (Session Exit Gate)

Run `make clean-check` (`bash scripts/clean-state-check.sh .`) and verify all five dimensions below before closing any session or creating a handoff commit.

## 1. Build & Architecture Integrity
- [ ] `bash scripts/check-arch.sh` exits 0 (`0` violations across `.harness/arch-rules.json`).
- [ ] Python modules compile cleanly (`python -m compileall -q src`).
- [ ] Frontend (once scaffolded in `F11`) builds cleanly to `src/assistant/static/` with zero external CDN URLs, and the committed bundle has no diff after a fresh build.

## 2. Automated Tests
- [ ] `make test` (`pytest`) passes with zero failing tests.
- [ ] Cross-component changes pass `make e2e`.

## 3. Feature List & WIP Discipline
- [ ] `feature_list.json` passes `python scripts/feature_state.py validate` and accurately reflects verified state.
- [ ] `WIP<=1` holds (at most one `active` feature; `0` active features when cleanly clocked out between milestones).
- [ ] No feature was manually edited to `passing` without `make verify-feature F=<ID>`.

## 4. Zero Debug Artifacts & Secret Hygiene
- [ ] Zero `*.tmp`, `*.bak`, `debug_*`, or stray scratch dumps in tracked directories.
- [ ] No plaintext API keys committed to `config/api_keys.yaml` or `.env`.
- [ ] No prompt/response contents present in committed sample logs.
- [ ] No orphan background processes left bound on `:8081`, `:8082`, `:8000`, `:8001`, or `:8099`.

## 5. Restartable Startup & Handoff State
- [ ] `./init.sh` exits 0 from a fresh shell.
- [ ] `PROGRESS.md`, `session-handoff.md`, and `docs/quality-document.md` reflect the latest commit and concrete next step.
