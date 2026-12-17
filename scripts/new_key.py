"""CLI to create or rotate per-application API keys in `config/api_keys.yaml`.

Prints the generated `secrets.token_urlsafe(32)` key ONCE to stdout and persists
ONLY its SHA-256 hex digest in `config/api_keys.yaml`.

Usage:
    python scripts/new_key.py app_dokumen
    python scripts/new_key.py penguji_demo --no-rotate
    python scripts/new_key.py --list
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.common.auth import load_api_keys_registry, register_or_rotate_key  # noqa: E402


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate or rotate a SHA-256 hashed API key for the Private AI Gateway."
    )
    parser.add_argument(
        "app_name",
        nargs="?",
        help="Client application identifier (e.g. app_dokumen, app_hr, penguji_demo).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "api_keys.yaml",
        help="Path to api_keys.yaml (defaults to config/api_keys.yaml).",
    )
    parser.add_argument(
        "--no-rotate",
        action="store_true",
        help="Keep existing hashes for this app_name instead of revoking previous ones.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List registered application names and hash prefixes (no secrets exist on disk).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.list:
        registry = load_api_keys_registry(args.config)
        if not registry.keys:
            print(f"No API keys registered in {args.config}.")
            return 0
        for digest, owner in sorted(registry.keys.items(), key=lambda item: (item[1], item[0])):
            print(f"{owner}\tsha256:{digest[:12]}...")
        return 0

    if not args.app_name:
        parser.error("app_name is required unless --list is specified.")

    raw_key, digest, revoked = register_or_rotate_key(
        args.config,
        args.app_name,
        rotate=not args.no_rotate,
    )
    print(f"Application : {args.app_name}")
    print(f"API Key     : {raw_key}")
    print(f"SHA-256     : {digest}")
    print(f"Revoked old : {revoked}")
    print("IMPORTANT   : Save this API Key now. Only its SHA-256 hash was stored on disk.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
