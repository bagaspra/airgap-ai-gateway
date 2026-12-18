"""Layer 3 live 5-process E2E test for F18: offline PDF/DOCX var/inbox/ reindex & approval."""

from __future__ import annotations

import os

import docx
import httpx
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

import manage
from src.common.config import get_project_root, load_app_settings, load_assets_config


def test_live_inbox_pdf_docx_reindex_and_optin_query(monkeypatch) -> None:
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    assert os.environ.get("HF_HUB_OFFLINE") == "1"

    root = get_project_root()
    settings = load_app_settings()
    assets = load_assets_config()

    inbox_dir = root / "var" / "inbox"
    inbox_dir.mkdir(parents=True, exist_ok=True)
    docx_fixture = inbox_dir / "D91_inbox_jadwal.docx"
    pdf_scan_fixture = inbox_dir / "D92_inbox_scan_kosong.pdf"

    d = docx.Document()
    d.add_paragraph("D91 Jadwal Pemeliharaan Server Lokal")
    d.add_paragraph("Pemeliharaan server lokal rutin dilakukan setiap hari Minggu pukul 02.00 WIB.")
    d.save(str(docx_fixture))

    c = canvas.Canvas(str(pdf_scan_fixture), pagesize=A4)
    c.showPage()
    c.save()

    manage.stop_all_services(root=root, settings=settings)
    try:
        manage.start_services(settings, assets, root=root, variant="vulkan")
        base_url = f"http://{settings.assistant_host}:{settings.assistant_port}"
        with httpx.Client(timeout=60.0, trust_env=False) as client:
            reidx = client.post(f"{base_url}/api/reindex")
            assert reidx.status_code == 200
            assert "D91_inbox_jadwal.docx" in reidx.json()["perlu_review_docs"]

            gov = client.get(f"{base_url}/api/governance")
            assert gov.status_code == 200
            diffs = gov.json()["diffs"]
            assert any(
                df["file_name"] == "D92_inbox_scan_kosong.pdf"
                and df["kind"] == "tidak_ada_teks_ekstrak"
                for df in diffs
            )

            ask = client.post(
                f"{base_url}/api/ask",
                json={
                    "question": "Kapan pemeliharaan server lokal rutin dilakukan menurut dokumen D91?",
                    "include_review": True,
                },
            )
            assert ask.status_code == 200
            adata = ask.json()
            assert adata["tahu"] is True
            assert "PERLU REVIEW" in adata["jawaban"]
            assert any(s["doc_id"] == "D91" for s in adata["sources"])
    finally:
        docx_fixture.unlink(missing_ok=True)
        pdf_scan_fixture.unlink(missing_ok=True)
        manage.stop_all_services(root=root, settings=settings)
