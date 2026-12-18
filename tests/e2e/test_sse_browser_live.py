"""Layer 3 live 5-process Playwright E2E test for F16: stage-progress guarded SSE in browser."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import manage
from scripts.setup_assets import resolve_cached_chromium_executable
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_browser_uses_stage_sse_stream_without_errors(monkeypatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    console_errors: list[str] = []
    page_errors: list[str] = []
    external_requests: list[str] = []
    stream_requests: list[int] = []

    manage.stop_all_services(root=root, settings=settings)
    try:
        manage.start_services(settings, assets, root=root, variant="vulkan")
        base_url = f"http://{settings.assistant_host}:{settings.assistant_port}"
        exe_path = resolve_cached_chromium_executable()

        with sync_playwright() as pw:
            launch_kwargs: dict[str, object] = {"headless": True}
            if exe_path is not None:
                launch_kwargs["executable_path"] = str(exe_path)
            browser = pw.chromium.launch(**launch_kwargs)
            try:
                context = browser.new_context(viewport={"width": 1440, "height": 900})

                def _intercept_route(route) -> None:  # type: ignore[no-untyped-def]
                    url = route.request.url
                    parsed = urlparse(url)
                    if parsed.scheme in {"data", "blob"} or parsed.hostname == "127.0.0.1":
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
                        stream_requests.append(resp.status)
                        if resp.url.endswith("/api/ask/stream")
                        else None
                    ),
                )

                page.goto(base_url, wait_until="domcontentloaded")
                page.get_by_role("heading", name="Asisten & Governance Dokumen").wait_for()
                page.get_by_label("Pertanyaan Kebijakan atau Indikator").fill(
                    "Apa definisi dan target minimal ruang terbuka hijau I2?"
                )
                page.get_by_role("button", name="Tanya Dokumen").click()
                page.get_by_text("TERVERIFIKASI RAG").wait_for(timeout=60_000)

                stages_region = page.get_by_label("Tahapan pemrosesan")
                stages_region.wait_for()
                stages_text = stages_region.inner_text()
                assert "ms)" in stages_text
                assert "Validasi sitasi & angka" in stages_text
                assert "30%" in page.locator("main").inner_text()

                context.close()
            finally:
                browser.close()
    finally:
        manage.stop_all_services(root=root, settings=settings)

    assert stream_requests == [200], f"Expected POST /api/ask/stream 200, got {stream_requests}"
    assert external_requests == [], f"Unexpected external requests: {external_requests}"
    assert console_errors == [], f"Browser console.error emitted: {console_errors}"
    assert page_errors == [], f"Uncaught browser pageerror: {page_errors}"
