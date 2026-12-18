"""Layer 2 verification tests for F14: Playwright headless Chromium offline UI verification."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

import httpx
import uvicorn
from playwright.sync_api import sync_playwright

from scripts.setup_assets import (
    build_parser,
    provision_playwright_chromium,
    resolve_cached_chromium_executable,
)
from src.assistant.app import create_assistant_app
from src.common.config import AppSettings, get_project_root


def _reserve_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextmanager
def _run_ephemeral_assistant_server(tmp_path: Path) -> Iterator[str]:
    root = get_project_root()
    port = _reserve_free_port()
    settings = AppSettings(
        assistant_host="127.0.0.1",
        assistant_port=port,
        gateway_port=_reserve_free_port(),
        app_dokumen_api_key="sk-test-browser-never-leaked",
    )
    app = create_assistant_app(
        settings=settings,
        root=root,
        index_dir=tmp_path / "index",
        outbox_db_path=tmp_path / "outbox.sqlite",
        report_path=tmp_path / "hasil_indikator.json",
        audit_log_path=tmp_path / "gateway_audit.jsonl",
        security_log_path=tmp_path / "security_warnings.jsonl",
    )
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.monotonic() + 10.0
    ready = False
    with httpx.Client(timeout=1.0, trust_env=False) as client:
        while time.monotonic() < deadline:
            try:
                resp = client.get(f"{base_url}/health")
                if resp.status_code == 200:
                    ready = True
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.05)

    if not ready:
        server.should_exit = True
        thread.join(timeout=3.0)
        raise RuntimeError(f"Ephemeral assistant server failed to start on {base_url}")

    try:
        yield base_url
    finally:
        server.should_exit = True
        thread.join(timeout=5.0)


def test_setup_assets_with_browser_flag_verifies_cached_chromium() -> None:
    parser = build_parser()
    args = parser.parse_args(["--verify-only", "--skip-models", "--with-browser"])
    assert args.with_browser is True
    assert args.verify_only is True

    exe_path = provision_playwright_chromium(verify_only=True)
    assert exe_path.is_file(), f"Cached Chromium executable missing at {exe_path}"


def test_headless_browser_renders_workspaces_mobile_escape_and_zero_external_requests(
    tmp_path: Path,
) -> None:
    console_errors: list[str] = []
    page_errors: list[str] = []
    external_requests: list[str] = []
    loopback_requests: list[str] = []
    server_5xx_responses: list[str] = []

    exe_path = resolve_cached_chromium_executable()
    with _run_ephemeral_assistant_server(tmp_path) as base_url, sync_playwright() as pw:
        launch_kwargs: dict[str, object] = {"headless": True}
        if exe_path is not None:
            launch_kwargs["executable_path"] = str(exe_path)
        browser = pw.chromium.launch(**launch_kwargs)
        try:
            context = browser.new_context(viewport={"width": 1440, "height": 900})

            def _intercept_route(route) -> None:  # type: ignore[no-untyped-def]
                url = route.request.url
                parsed = urlparse(url)
                if parsed.scheme in {"data", "blob"}:
                    route.continue_()
                    return
                if parsed.hostname == "127.0.0.1":
                    loopback_requests.append(url)
                    route.continue_()
                else:
                    external_requests.append(url)
                    route.abort("blockedbyclient")

            context.route("**/*", _intercept_route)
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))
            page.on(
                "response",
                lambda resp: (
                    server_5xx_responses.append(f"{resp.status} {resp.url}")
                    if resp.status >= 500
                    else None
                ),
            )

            # 1. Initial load: Asisten & Governance workspace + local Geist fonts
            page.goto(base_url, wait_until="domcontentloaded")
            page.get_by_role("heading", name="Asisten & Governance Dokumen").wait_for()
            page.get_by_text("D02_pedoman_2026.md").wait_for()
            page.get_by_text("D04_memo.md").wait_for()

            # Execute deterministic calculator route from browser (LLM=0)
            page.get_by_role("button", name="Capaian I1 & I2").click()
            page.get_by_role("button", name="Tanya Dokumen").click()
            page.get_by_text("RUTE KALKULATOR DECIMAL (LLM=0)").wait_for()
            body_text = page.locator("main").inner_text()
            assert "96.47%" in body_text
            assert "128.89%" in body_text
            assert "sk-test-browser-never-leaked" not in page.content()

            # 2. Switch to Indikator & Outbox workspace
            sidebar_nav = page.get_by_role("navigation", name="Ruang Kerja Utama")
            sidebar_nav.get_by_role("button", name="Indikator & Outbox").click()
            page.get_by_role("heading", name="Kalkulator Indikator & Outbox Sync").wait_for()
            table_text = page.locator("table").first.inner_text()
            assert "96.47%" in table_text
            assert "128.89%" in table_text
            assert "rumus belum disahkan" in table_text
            assert "belum ada data" in table_text
            assert "tidak valid" in table_text

            # 3. Switch to Keamanan & Telemetri workspace
            sidebar_nav.get_by_role("button", name="Keamanan & Telemetri").click()
            page.get_by_role("heading", name="Keamanan Gateway & Telemetri").wait_for()
            page.get_by_role("heading", name="Probe Autentikasi Gateway (:8000)").wait_for()

            # 4. Mobile drawer open + Escape close + focus restoration
            page.set_viewport_size({"width": 390, "height": 844})
            toggle_btn = page.get_by_role("button", name="Toggle navigasi")
            toggle_btn.wait_for(state="visible")
            assert toggle_btn.get_attribute("aria-expanded") == "false"

            toggle_btn.click()
            mobile_nav = page.get_by_role("navigation", name="Navigasi Mobile")
            mobile_nav.wait_for(state="visible")
            assert toggle_btn.get_attribute("aria-expanded") == "true"

            page.keyboard.press("Escape")
            mobile_nav.wait_for(state="hidden")
            assert toggle_btn.get_attribute("aria-expanded") == "false"
            focused_label = page.evaluate(
                "() => document.activeElement?.getAttribute('aria-label') || ''"
            )
            assert focused_label == "Toggle navigasi"

            context.close()
        finally:
            browser.close()

    assert external_requests == [], f"Unexpected external requests: {external_requests}"
    assert console_errors == [], f"Browser console.error emitted: {console_errors}"
    assert page_errors == [], f"Uncaught browser pageerror: {page_errors}"
    assert server_5xx_responses == [], f"HTTP 5xx responses observed: {server_5xx_responses}"
    assert any("/fonts/geist-" in u for u in loopback_requests), (
        "Expected self-hosted Geist .woff2 fonts to load over 127.0.0.1"
    )
