#!/usr/bin/env bash
# Structured JSONL runtime session trace collector (L11)
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TRACE_DIR="$ROOT_DIR/.harness/traces"
TRACE_FILE="$TRACE_DIR/traces.jsonl"
mkdir -p "$TRACE_DIR"

EVENT="${1:-heartbeat}"
DETAIL="${2:-}"
TS="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"
COMMIT="$(git -C "$ROOT_DIR" rev-parse --short HEAD 2>/dev/null || echo 'none')"

printf '{"timestamp":"%s","event":"%s","detail":"%s","commit":"%s"}\n' \
  "$TS" "$EVENT" "$DETAIL" "$COMMIT" >> "$TRACE_FILE"
echo "[session-trace] recorded event=$EVENT detail=$DETAIL"
