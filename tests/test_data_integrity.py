"""Layer 2 tests for F01: untouched assessment data integrity against data/SHA256SUMS."""

from __future__ import annotations

import hashlib
from pathlib import Path

from src.common.config import get_project_root

EXPECTED_ASSESSMENT_FILES = {
    "api_tiruan.py": "8ece9d48ce5214f3f3354296e9436ac1f960c32767e6fde89e3c5331f61e09ba",
    "dokumen/D01_pedoman_2025.md": "855ca898185f0a374518019eaa816f7574a4c65cdba9a8b11546f15ab0ceb6df",
    "dokumen/D02_pedoman_2026.md": "db107d96e9b9ca6374b61150b126e58af83284ed606c25795e3193d347680cc2",
    "dokumen/D03_definisi.md": "11a8e297166a477c280c7f622b231b9e4f579b7a351d7bd2586e54fc1714d6de",
    "dokumen/D04_memo.md": "b1379766c747cfbfcbd42fc9d8e99f386c0d06fefa7fcba41f77ab957f56b492",
    "indikator.csv": "f0a2352f47ff480a0ae77cbda793ad13f38aa9baf1c57d253bfaa4f26bcdb7e2",
}


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _parse_sha256sums(manifest_path: Path) -> dict[str, str]:
    entries: dict[str, str] = {}
    for raw_line in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        parts = line.split("  ", maxsplit=1)
        assert len(parts) == 2, f"Malformed SHA256SUMS line: {raw_line!r}"
        digest, rel_path = parts
        entries[rel_path] = digest
    return entries


def test_sha256sums_manifest_matches_original_assessment_package() -> None:
    data_dir = get_project_root() / "data"
    manifest_path = data_dir / "SHA256SUMS"
    assert manifest_path.is_file(), "data/SHA256SUMS is missing"

    parsed = _parse_sha256sums(manifest_path)
    assert parsed == EXPECTED_ASSESSMENT_FILES


def test_every_data_file_matches_sha256sums_byte_for_byte() -> None:
    data_dir = get_project_root() / "data"
    parsed = _parse_sha256sums(data_dir / "SHA256SUMS")

    actual_files = {
        p.relative_to(data_dir).as_posix()
        for p in data_dir.rglob("*")
        if p.is_file() and p.name != "SHA256SUMS" and "__pycache__" not in p.parts
    }
    assert actual_files == set(parsed.keys()), (
        f"Unexpected or missing files in data/: actual={sorted(actual_files)}, "
        f"expected={sorted(parsed.keys())}"
    )

    for rel_path, expected_digest in parsed.items():
        file_path = data_dir / rel_path
        assert file_path.is_file(), f"Missing assessment file: {file_path}"
        actual_digest = _sha256_file(file_path)
        assert actual_digest == expected_digest, (
            f"Assessment file {rel_path} was modified! "
            f"expected={expected_digest}, actual={actual_digest}"
        )
