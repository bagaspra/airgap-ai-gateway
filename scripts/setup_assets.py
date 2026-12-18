"""One-time offline asset provisioner with strict SHA-256 verification.

Downloads pinned `llama-server` binaries (`vulkan` and/or `cpu`) and GGUF models
(`Qwen3-4B-Instruct-2507` Apache-2.0, `bge-m3` MIT) declared in `config/assets.yaml`.
Refuses and aborts on any SHA-256 mismatch (both for pre-existing local files and
freshly downloaded files unless `--force-redownload` is explicitly passed).
Supports HTTP Range resume for large GGUF downloads on slow links.

Usage:
    python scripts/setup_assets.py --variant vulkan
    python scripts/setup_assets.py --variant cpu --skip-models
    python scripts/setup_assets.py --verify-only
"""

from __future__ import annotations

import argparse
import hashlib
import os
import subprocess
import sys
import zipfile
from pathlib import Path

import httpx

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.common.config import AssetsConfig, load_assets_config  # noqa: E402

CHUNK_SIZE = 1024 * 1024  # 1 MiB


class ChecksumMismatchError(RuntimeError):
    """Raised when a downloaded or cached asset fails SHA-256 verification."""


def compute_sha256(path: Path) -> str:
    """Compute lowercase SHA-256 hex digest of `path` using streaming reads."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK_SIZE):
            digest.update(chunk)
    return digest.hexdigest()


def verify_file_sha256(path: Path, expected_sha256: str) -> None:
    """Verify `path` matches `expected_sha256`; raise `ChecksumMismatchError` otherwise."""
    if not path.is_file():
        raise FileNotFoundError(f"Asset file not found: {path}")
    actual = compute_sha256(path)
    expected = expected_sha256.strip().lower()
    if actual != expected:
        raise ChecksumMismatchError(
            f"SHA-256 mismatch for {path.name}: expected {expected}, got {actual}."
        )


def download_with_resume(
    url: str,
    dest_path: Path,
    expected_sha256: str,
    expected_size: int | None = None,
    *,
    client: httpx.Client | None = None,
    force_redownload: bool = False,
) -> Path:
    """Download `url` to `dest_path` (resuming `.part` if present) and verify SHA-256.

    If `dest_path` already exists on disk, its SHA-256 is verified immediately.
    On mismatch, raises `ChecksumMismatchError` without deleting the file unless
    `force_redownload=True` is explicitly passed.
    """
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.is_file():
        try:
            verify_file_sha256(dest_path, expected_sha256)
            print(f"[setup_assets] OK (cached): {dest_path.name}")
            return dest_path
        except ChecksumMismatchError:
            if not force_redownload:
                raise
            print(
                f"[setup_assets] Cached file {dest_path.name} failed SHA-256; "
                "--force-redownload enabled, removing and re-downloading."
            )
            dest_path.unlink()

    part_path = dest_path.with_suffix(dest_path.suffix + ".part")
    existing_bytes = part_path.stat().st_size if part_path.is_file() else 0
    headers: dict[str, str] = {}
    if existing_bytes > 0:
        headers["Range"] = f"bytes={existing_bytes}-"

    owns_client = client is None
    http = client or httpx.Client(timeout=httpx.Timeout(30.0, read=120.0), follow_redirects=True)
    try:
        with http.stream("GET", url, headers=headers) as resp:
            if resp.status_code == 416 and expected_size and existing_bytes >= expected_size:
                part_path.replace(dest_path)
            else:
                resp.raise_for_status()
                mode = "ab" if resp.status_code == 206 else "wb"
                written = existing_bytes if resp.status_code == 206 else 0
                last_pct = -1
                with part_path.open(mode) as handle:
                    for chunk in resp.iter_bytes(chunk_size=CHUNK_SIZE):
                        handle.write(chunk)
                        written += len(chunk)
                        if expected_size:
                            pct = int((written * 100) / expected_size)
                            if pct >= last_pct + 5 or pct == 100:
                                last_pct = pct
                                mb_done = written / (1024 * 1024)
                                mb_tot = expected_size / (1024 * 1024)
                                print(
                                    f"[setup_assets] {dest_path.name}: {pct}% ({mb_done:.1f}/{mb_tot:.1f} MiB)",
                                    flush=True,
                                )
                part_path.replace(dest_path)
    finally:
        if owns_client:
            http.close()

    try:
        verify_file_sha256(dest_path, expected_sha256)
    except ChecksumMismatchError:
        quarantined = dest_path.with_suffix(dest_path.suffix + ".bad")
        if quarantined.exists():
            quarantined.unlink()
        dest_path.replace(quarantined)
        raise

    print(f"[setup_assets] VERIFIED SHA-256: {dest_path.name}")
    return dest_path


def extract_zip_archive(archive_path: Path, target_dir: Path, executable_name: str) -> Path:
    """Safely extract `archive_path` into `target_dir` and return path to `executable_name`."""
    target_dir.mkdir(parents=True, exist_ok=True)
    resolved_target = target_dir.resolve()
    with zipfile.ZipFile(archive_path, "r") as zf:
        for member in zf.infolist():
            dest = (resolved_target / member.filename).resolve()
            if not dest.is_relative_to(resolved_target):
                raise ValueError(f"Unsafe zip path traversal entry: {member.filename}")
        zf.extractall(resolved_target)

    exe_path = target_dir / executable_name
    if not exe_path.is_file():
        matches = list(target_dir.rglob(executable_name))
        if not matches:
            raise FileNotFoundError(
                f"Expected executable {executable_name!r} not found after extracting {archive_path}"
            )
        exe_path = matches[0]
    return exe_path


def resolve_cached_chromium_executable() -> Path | None:
    """Resolve an already-cached Playwright Chromium/headless-shell binary on disk."""
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        default_exe = Path(pw.chromium.executable_path)
    if default_exe.is_file():
        return default_exe

    ms_pw_root = Path(
        os.environ.get("PLAYWRIGHT_BROWSERS_PATH")
        or (Path.home() / "AppData" / "Local" / "ms-playwright")
    )
    if ms_pw_root.is_dir():
        for pattern in (
            "chromium_headless_shell-*/chrome-headless-shell-win64/chrome-headless-shell.exe",
            "chromium-*/chrome-win64/chrome.exe",
            "chromium_headless_shell-*/chrome-linux/headless_shell",
            "chromium-*/chrome-linux/chrome",
        ):
            matches = sorted(ms_pw_root.glob(pattern), reverse=True)
            for match in matches:
                if match.is_file():
                    return match
    return None


def provision_playwright_chromium(*, verify_only: bool = False) -> Path:
    """Install or verify local Playwright Chromium binary for offline browser E2E checks."""
    try:
        import playwright  # noqa: F401
    except ImportError as exc:
        raise RuntimeError(
            "Playwright package is not installed; run `uv sync --dev` while online."
        ) from exc

    cached = resolve_cached_chromium_executable()
    if cached is not None:
        print(f"[setup_assets] OK (Playwright Chromium): {cached}", flush=True)
        return cached

    if not verify_only:
        print("[setup_assets] Installing/caching Playwright Chromium binary...", flush=True)
        subprocess.run(
            [sys.executable, "-m", "playwright", "install", "chromium"],
            check=True,
        )
        cached = resolve_cached_chromium_executable()
        if cached is not None:
            print(f"[setup_assets] OK (Playwright Chromium): {cached}", flush=True)
            return cached

    raise FileNotFoundError(
        "Playwright Chromium executable not found in local cache. "
        "Run `python scripts/setup_assets.py --with-browser` while online."
    )


def provision_assets(
    assets: AssetsConfig,
    *,
    root: Path = PROJECT_ROOT,
    variant: str = "vulkan",
    verify_only: bool = False,
    skip_models: bool = False,
    force_redownload: bool = False,
    with_browser: bool = False,
    client: httpx.Client | None = None,
) -> dict[str, Path]:
    """Download/verify pinned binaries and models into isolated variant dirs; returns paths."""
    resolved: dict[str, Path] = {}
    selected_variants = list(assets.binaries.keys()) if variant == "all" else [variant]
    cache_dir = root / "bin" / "_downloads"

    for key in selected_variants:
        if key not in assets.binaries:
            raise KeyError(f"Unknown binary variant {key!r} in config/assets.yaml")
        spec = assets.binaries[key]
        archive_path = cache_dir / spec.filename
        extract_dir = root / spec.extract_dir
        exe_path = extract_dir / spec.executable

        if verify_only:
            verify_file_sha256(archive_path, spec.sha256)
            if not exe_path.is_file():
                raise FileNotFoundError(f"Extracted executable missing: {exe_path}")
        else:
            download_with_resume(
                spec.url,
                archive_path,
                spec.sha256,
                spec.size_bytes,
                client=client,
                force_redownload=force_redownload,
            )
            if not exe_path.is_file():
                exe_path = extract_zip_archive(archive_path, extract_dir, spec.executable)
        resolved[f"bin:{key}"] = exe_path

    if not skip_models:
        for model_key, model_spec in assets.models.items():
            dest_path = root / model_spec.dest
            if verify_only:
                verify_file_sha256(dest_path, model_spec.sha256)
            else:
                download_with_resume(
                    model_spec.url,
                    dest_path,
                    model_spec.sha256,
                    model_spec.size_bytes,
                    client=client,
                    force_redownload=force_redownload,
                )
            resolved[f"model:{model_key}"] = dest_path

    if with_browser:
        resolved["browser:chromium"] = provision_playwright_chromium(verify_only=verify_only)

    return resolved


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Provision and SHA-256 verify offline llama-server binaries and GGUF models."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=PROJECT_ROOT / "config" / "assets.yaml",
        help="Path to assets.yaml.",
    )
    parser.add_argument(
        "--variant",
        choices=("vulkan", "cpu", "all"),
        default="vulkan",
        help="llama-server binary variant to provision (default: vulkan).",
    )
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="Verify SHA-256 of already-downloaded assets without downloading.",
    )
    parser.add_argument(
        "--skip-models",
        action="store_true",
        help="Provision/verify only llama-server binaries.",
    )
    parser.add_argument(
        "--force-redownload",
        action="store_true",
        help="Delete and re-download cached files that fail SHA-256 verification.",
    )
    parser.add_argument(
        "--with-browser",
        action="store_true",
        help="Also install/verify local Playwright Chromium binary for offline UI verification.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    assets = load_assets_config(args.config)
    resolved = provision_assets(
        assets,
        root=PROJECT_ROOT,
        variant=args.variant,
        verify_only=args.verify_only,
        skip_models=args.skip_models,
        force_redownload=args.force_redownload,
        with_browser=args.with_browser,
    )
    for name, path in resolved.items():
        print(f"READY {name} -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
