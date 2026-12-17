"""Feature state machine helper for feature_list.json.

Single place that enforces the harness rules from AGENTS.md so the bash gates
stay thin:
  - states: not_started -> active -> passing (no skipping)
  - WIP=1: at most one feature is active
  - a feature may only be activated when all its dependencies are passing

Usage:
  python scripts/feature_state.py validate
  python scripts/feature_state.py activate <ID>
  python scripts/feature_state.py layers <ID>          # TSV: idx, label, cmd, repair
  python scripts/feature_state.py check-verifiable <ID>
  python scripts/feature_state.py mark-passing <ID> <evidence>
"""

from __future__ import annotations

import json
import pathlib
import sys

FEATURE_FILE = pathlib.Path(__file__).resolve().parent.parent / "feature_list.json"
STATES = {"not_started", "active", "passing"}
REQUIRED_KEYS = {"id", "name", "description", "behavior", "state", "dependencies", "evidence", "layers"}
# Removed in the 2026-12-17 restructure; kept here so they cannot creep back and drift.
FORBIDDEN_KEYS = {"status", "verification"}


def load() -> dict:
    return json.loads(FEATURE_FILE.read_text(encoding="utf-8"))


def save(data: dict) -> None:
    FEATURE_FILE.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def fail(msg: str) -> None:
    sys.exit(f"FAIL: {msg}")


def find(data: dict, fid: str) -> dict:
    for feat in data.get("features", []):
        if feat["id"] == fid:
            return feat
    fail(f"feature {fid} not found in feature_list.json")
    raise AssertionError  # unreachable, keeps type checkers quiet


def validate(data: dict) -> list[str]:
    errors: list[str] = []
    features = data.get("features", [])
    if not features:
        return ["feature_list.json has 0 features"]
    ids = [f.get("id") for f in features]
    if len(ids) != len(set(ids)):
        errors.append(f"duplicate feature ids: {ids}")
    known = set(ids)
    by_id = {f.get("id"): f for f in features}
    for feat in features:
        fid = feat.get("id", "?")
        missing = REQUIRED_KEYS - feat.keys()
        if missing:
            errors.append(f"{fid}: missing keys {sorted(missing)}")
        stale = FORBIDDEN_KEYS & feat.keys()
        if stale:
            errors.append(f"{fid}: forbidden duplicate keys {sorted(stale)} (use 'state' and 'layers' only)")
        if feat.get("state") not in STATES:
            errors.append(f"{fid}: invalid state {feat.get('state')!r}")
        for dep in feat.get("dependencies", []):
            if dep not in known:
                errors.append(f"{fid}: unknown dependency {dep}")
            elif feat.get("state") in {"active", "passing"} and by_id[dep].get("state") != "passing":
                errors.append(f"{fid}: is {feat.get('state')} but dependency {dep} is not passing")
        if not feat.get("layers"):
            errors.append(f"{fid}: has no verification layers")
    active = [f["id"] for f in features if f.get("state") == "active"]
    if len(active) > 1:
        errors.append(f"WIP=1 violated, multiple active features: {active}")
    return errors


def cmd_validate() -> None:
    data = load()
    errors = validate(data)
    if errors:
        fail("feature_list.json invalid:\n  - " + "\n  - ".join(errors))
    features = data["features"]
    active = [f["id"] for f in features if f["state"] == "active"]
    passing = sum(f["state"] == "passing" for f in features)
    print(f"  OK: {len(features)} features tracked, passing={passing}, active={active}")


def cmd_activate(fid: str) -> None:
    data = load()
    feat = find(data, fid)
    if feat["state"] != "not_started":
        fail(f"{fid} is '{feat['state']}', only not_started features can be activated")
    active = [f["id"] for f in data["features"] if f["state"] == "active"]
    if active:
        fail(f"WIP=1: {active[0]} is still active; verify it before activating {fid}")
    by_id = {f["id"]: f for f in data["features"]}
    blocked = [d for d in feat["dependencies"] if by_id[d]["state"] != "passing"]
    if blocked:
        fail(f"{fid} depends on non-passing features: {blocked}")
    feat["state"] = "active"
    save(data)
    print(f"[ACTIVATED] {fid} -> active")


def cmd_layers(fid: str) -> None:
    feat = find(load(), fid)
    for idx, layer in enumerate(feat["layers"], start=1):
        print(f"{idx}\t{layer['label']}\t{layer['cmd']}\t{layer['repair']}")


def cmd_check_verifiable(fid: str) -> None:
    data = load()
    feat = find(data, fid)
    if feat["state"] != "active":
        fail(f"{fid} is '{feat['state']}'; run 'make activate-feature F={fid}' first (no skipping states)")
    errors = validate(data)
    if errors:
        fail("feature_list.json invalid:\n  - " + "\n  - ".join(errors))


def cmd_mark_passing(fid: str, evidence: str) -> None:
    data = load()
    feat = find(data, fid)
    if feat["state"] != "active":
        fail(f"{fid} is '{feat['state']}', expected active")
    feat["state"] = "passing"
    feat["evidence"] = evidence
    save(data)
    print(f"[VERIFIED] {fid} -> passing ({evidence})")


def main(argv: list[str]) -> None:
    if not argv:
        fail(__doc__ or "missing command")
    command, args = argv[0], argv[1:]
    if command == "validate" and not args:
        cmd_validate()
    elif command == "activate" and len(args) == 1:
        cmd_activate(args[0])
    elif command == "layers" and len(args) == 1:
        cmd_layers(args[0])
    elif command == "check-verifiable" and len(args) == 1:
        cmd_check_verifiable(args[0])
    elif command == "mark-passing" and len(args) == 2:
        cmd_mark_passing(args[0], args[1])
    else:
        fail(f"unknown command or wrong arguments: {' '.join(argv)}")


if __name__ == "__main__":
    main(sys.argv[1:])
