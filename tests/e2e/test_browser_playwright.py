"""Layer 3 live 5-process Playwright browser E2E test for F14."""

from __future__ import annotations

import os
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

import manage
from scripts.setup_assets import resolve_cached_chromium_executable
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_five_process_browser_ask_outbox_sync_and_security_probe(monkeypatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()
    report_file = root / "reports" / "hasil_indikator.json"
    saved_report_bytes = report_file.read_bytes() if report_file.is_file() else None

    console_errors: list[str] = []
    page_errors: list[str] = []
    external_requests: list[str] = []
    server_5xx_responses: list[str] = []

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
                        server_5xx_responses.append(f"{resp.status} {resp.url}")
                        if resp.status >= 500
                        else None
                    ),
                )

                # 1. Live RAG + Qwen3-4B ask in Asisten workspace
                page.goto(base_url, wait_until="domcontentloaded")
                page.get_by_role("heading", name="Asisten & Governance Dokumen").wait_for()
                page.get_by_label("Pertanyaan Kebijakan atau Indikator").fill(
                    "Apa definisi dan target minimal ruang terbuka hijau I2?"
                )
                page.get_by_role("button", name="Tanya Dokumen").click()
                page.get_by_text("TERVERIFIKASI RAG").wait_for(timeout=60_000)

                main_text = page.locator("main").inner_text()
                assert "30%" in main_text
                assert "D03" in main_text
                page.get_by_role("heading", name="Sumber Terverifikasi").wait_for()

                # 2. Live Outbox Sync against api_tiruan.py (:8099)
                sidebar_nav = page.get_by_role("navigation", name="Ruang Kerja Utama")
                sidebar_nav.get_by_role("button", name="Indikator & Outbox").click()
                page.get_by_role("heading", name="Kalkulator Indikator & Outbox Sync").wait_for()
                page.get_by_role("button", name="Hitung & Sinkronkan (:8099)").click()
                page.get_by_text("Remote :8099 =").wait_for(timeout=30_000)

                if "Remote :8099 = 5 entri unik" not in page.locator("main").inner_text():
                    page.get_by_role("button", name="Resume Pending").click()
                    page.get_by_text("Remote :8099 = 5 entri unik").wait_for(timeout=30_000)

                assert "sent=5" in page.locator("main").inner_text()

                # 3. Live Gateway 401/200 security probe & telemetry RSS check
                sidebar_nav.get_by_role("button", name="Keamanan & Telemetri").click()
                page.get_by_role("heading", name="Keamanan Gateway & Telemetri").wait_for()
                page.get_by_role("button", name="Uji Akses Gateway (401 / 200)").click()
                page.get_by_text("SEMUA LULUS").wait_for(timeout=15_000)

                sec_text = page.locator("main").inner_text()
                assert "HTTP 401" in sec_text
                assert "HTTP 200" in sec_text
                assert "MB" in sec_text

                context.close()
            finally:
                browser.close()
    finally:
        manage.stop_all_services(root=root, settings=settings)
        if saved_report_bytes is not None:
            report_file.write_bytes(saved_report_bytes)

    assert external_requests == [], f"Unexpected external requests: {external_requests}"
    assert console_errors == [], f"Browser console.error emitted: {console_errors}"
    assert page_errors == [], f"Uncaught browser pageerror: {page_errors}"
    assert server_5xx_responses == [], f"HTTP 5xx responses observed: {server_5xx_responses}"
