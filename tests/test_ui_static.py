"""Layer 2 verification tests for F11: compiled offline UI served by FastAPI `:8001`."""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from src.assistant.app import create_assistant_app
from src.common.config import AppSettings, get_project_root

_FORBIDDEN_EXTERNAL_RE = re.compile(
    r"https?://(?:fonts\.googleapis\.com|fonts\.gstatic\.com|api\.iconify\.design|cdn\.jsdelivr\.net|unpkg\.com)",
    re.IGNORECASE,
)

_EXPECTED_FONTS = [
    "geist-sans-latin-400-normal.woff2",
    "geist-sans-latin-500-normal.woff2",
    "geist-sans-latin-600-normal.woff2",
    "geist-mono-latin-400-normal.woff2",
    "geist-mono-latin-500-normal.woff2",
    "geist-mono-latin-600-normal.woff2",
]


def test_compiled_static_bundle_exists_and_has_zero_cdn_or_secrets() -> None:
    root = get_project_root()
    static_dir = root / "src" / "assistant" / "static"
    index_html = static_dir / "index.html"
    assert index_html.is_file(), "Compiled src/assistant/static/index.html is missing."

    for font_name in _EXPECTED_FONTS:
        assert (static_dir / "fonts" / font_name).is_file(), f"Missing local font: {font_name}"

    text_files = [
        p
        for p in static_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in {".html", ".js", ".css"}
    ]
    assert len(text_files) >= 3
    for file_path in text_files:
        content = file_path.read_text(encoding="utf-8", errors="replace")
        assert not _FORBIDDEN_EXTERNAL_RE.search(content), (
            f"External CDN URL detected in compiled asset {file_path}"
        )
        assert "APP_DOKUMEN_API_KEY" not in content
        assert "VITE_API_KEY" not in content


def test_fastapi_serves_offline_console_html_css_js_and_fonts(tmp_path: Path) -> None:
    root = get_project_root()
    secret = "sk-tata-secret-ui-must-never-leak"
    app = create_assistant_app(
        settings=AppSettings(app_dokumen_api_key=secret),
        root=root,
        index_dir=tmp_path / "idx",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "report.json",
    )
    client = TestClient(app)

    r_root = client.get("/")
    assert r_root.status_code == 200
    assert "text/html" in r_root.headers.get("content-type", "")
    assert "Tata Private AI Server" in r_root.text
    assert secret not in r_root.text

    # Verify bundled JS and CSS assets referenced by index.html return 200
    asset_paths = re.findall(r'(?:src|href)="(/assets/[^"]+)"', r_root.text)
    assert len(asset_paths) >= 2
    for asset_path in asset_paths:
        resp = client.get(asset_path)
        assert resp.status_code == 200
        assert secret not in resp.text

    # Verify all 6 local Geist .woff2 fonts return 200
    for font_name in _EXPECTED_FONTS:
        resp = client.get(f"/fonts/{font_name}")
        assert resp.status_code == 200
        assert len(resp.content) > 5000
