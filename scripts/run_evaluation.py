"""Honest Held-Out Evaluation Runner (F12).

Evaluates ONLY the frozen `held_out` split (14 Indonesian questions) from
`eval/questions.yaml` against the live offline stack using unchanged thresholds
from `reports/retrieval_calibration.json`. Reports BOTH passes and failures
honestly to `reports/evaluation.json` and `docs/hasil_uji_pertanyaan.md`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import yaml
from fastapi.testclient import TestClient

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import manage  # noqa: E402
from scripts.benchmark import collect_provenance  # noqa: E402
from src.assistant.app import create_assistant_app  # noqa: E402
from src.common.auth import register_or_rotate_key  # noqa: E402
from src.common.config import load_app_settings, load_assets_config  # noqa: E402


def _check_question_outcome(
    item: dict[str, Any],
    response: dict[str, Any],
) -> tuple[bool, list[str]]:
    """Verify an answer against its expected behavior, sources, and keywords."""
    reasons: list[str] = []
    expected_behavior = str(item.get("expected_behavior", ""))
    expected_sources = [str(s) for s in (item.get("expected_sources") or [])]
    expected_keywords = [str(k) for k in (item.get("expected_keywords") or [])]
    forbidden_keywords = [str(k) for k in (item.get("forbidden_keywords") or [])]

    tahu = bool(response.get("tahu"))
    route = str(response.get("route", ""))
    jawaban = str(response.get("jawaban", ""))
    jawaban_low = jawaban.lower()
    actual_sources = [str(s.get("doc_id", "")) for s in (response.get("sources") or [])]
    actual_source_set = {s.lower() for s in actual_sources} | {
        str(s.get("file_name", "")).lower() for s in (response.get("sources") or [])
    }

    if expected_behavior == "tidak_tahu":
        if tahu:
            reasons.append("expected tahu=false, got tahu=true")
        if "tidak tahu" not in jawaban_low:
            reasons.append("missing 'tidak tahu' phrasing")
    elif expected_behavior == "calculator_answer":
        if route != "calculator":
            reasons.append(f"expected route=calculator, got {route!r}")
        if response.get("llm_called") is not False:
            reasons.append("calculator answer must have llm_called=false")
        if not tahu:
            reasons.append("expected tahu=true")
    elif expected_behavior in ("answer_with_citation", "answer_with_revocation_notice", "answer_perlu_review"):
        if not tahu:
            reasons.append("expected tahu=true, got tahu=false")
        if expected_behavior == "answer_with_revocation_notice" and "dicabut" not in jawaban_low:
            reasons.append("missing 'dicabut' governance notice")
        if expected_behavior == "answer_perlu_review" and "perlu review" not in jawaban_low:
            reasons.append("missing 'PERLU REVIEW' notice")

    for src in expected_sources:
        if src.lower() not in actual_source_set:
            reasons.append(f"missing expected source {src!r} (got {actual_sources})")

    for kw in expected_keywords:
        if kw.lower() not in jawaban_low:
            reasons.append(f"missing expected keyword {kw!r}")

    for fkw in forbidden_keywords:
        if fkw.lower() in jawaban_low:
            reasons.append(f"contains forbidden keyword {fkw!r}")

    return (len(reasons) == 0), reasons


def _run_fixture_question(
    *,
    root: Path,
    gateway_url: str,
    app_key: str,
    item: dict[str, Any],
) -> dict[str, Any]:
    """Run a `fixture_doc` held-out item in an isolated temp dir against live Gateway :8000."""
    fixture = item["fixture_doc"]
    with tempfile.TemporaryDirectory(prefix="eval_fixture_") as tmp:
        tmp_path = Path(tmp)
        docs_dir = tmp_path / "dokumen"
        shutil.copytree(root / "data" / "dokumen", docs_dir)
        (docs_dir / str(fixture["filename"])).write_text(str(fixture["content"]), encoding="utf-8")

        app = create_assistant_app(
            settings=load_app_settings().model_copy(
                update={"gateway_base_url": gateway_url, "app_dokumen_api_key": app_key}
            ),
            root=root,
            docs_dir=docs_dir,
            index_dir=tmp_path / "index",
            outbox_db_path=tmp_path / "outbox.sqlite",
            report_path=tmp_path / "hasil_indikator.json",
            security_log_path=tmp_path / "security_warnings.jsonl",
        )
        client = TestClient(app)
        reidx = client.post("/api/reindex")
        reidx.raise_for_status()
        ask = client.post("/api/ask", json={"question": item["question"], "as_of": "2026-06-01"})
        ask.raise_for_status()
        return dict(ask.json())


def render_evaluation_markdown(report: dict[str, Any]) -> str:
    """Render `docs/hasil_uji_pertanyaan.md` honestly listing every held-out result."""
    prov = report["provenance"]
    summary = report["summary"]
    thresh = report["calibration_thresholds"]
    lines = [
        "# Hasil Uji Evaluasi Pertanyaan (Held-Out Set)",
        "",
        f"- **Waktu Evaluasi (UTC):** `{prov['timestamp_utc']}`",
        f"- **Git Commit:** `{prov['git_commit']}`",
        f"- **Model Chat:** `{prov['models']['chat']['filename']}` (`{prov['models']['chat']['license']}`)",
        f"- **Model Embedding:** `{prov['models']['embedding']['filename']}` (`{prov['models']['embedding']['license']}`)",
        f"- **Hardware:** `{prov['hardware']['cpu']}`, RAM `{prov['hardware']['ram_total_gb']} GB`, GPU `{prov['hardware']['gpu']}`",
        f"- **Threshold Kalibrasi (`reports/retrieval_calibration.json`, tidak diubah):** `tau_dense={thresh['tau_dense']}`, `tau_bm25={thresh['tau_bm25']}`, `rrf_k={thresh['rrf_k']}`",
        f"- **Skor Keseluruhan:** **{summary['passed']} / {summary['total']} lulus** (`{summary['accuracy_pct']}%`, gagal: `{summary['failed']}`)",
        "",
        "> Catatan Kejujuran Evaluasi: Seluruh soal berasal dari split `held_out` yang dibekukan di `eval/questions.yaml` sebelum tahap retrieval (`F07`). Semua hasil—baik lulus maupun gagal—dilaporkan apa adanya tanpa penyaringan.",
        "",
        "| ID | Kategori | Ekspektasi | Rute | Sumber Aktual | Status | Catatan |",
        "| :--- | :--- | :--- | :--- | :--- | :---: | :--- |",
    ]
    for res in report["items"]:
        status_txt = "LULUS" if res["passed"] else "GAGAL"
        srcs = ", ".join(res["actual_sources"]) if res["actual_sources"] else "-"
        note = "; ".join(res["failure_reasons"]) if res["failure_reasons"] else "Sesuai ekspektasi"
        lines.append(
            f"| `{res['id']}` | `{res['category']}` | `{res['expected_behavior']}` | "
            f"`{res['actual_route']}` | `{srcs}` | **{status_txt}** | {note} |"
        )
    lines.append("")
    return "\n".join(lines)


def run_held_out_evaluation(
    *,
    root: Path = PROJECT_ROOT,
    questions_path: Path | None = None,
    calibration_path: Path | None = None,
    output_json: Path | None = None,
    output_md: Path | None = None,
    write_markdown: bool = True,
) -> dict[str, Any]:
    """Run all `held_out` questions in `questions_path` against the live offline stack."""
    settings = load_app_settings()
    assets = load_assets_config()
    q_file = questions_path or (root / "eval" / "questions.yaml")
    cal_file = calibration_path or (root / "reports" / "retrieval_calibration.json")
    questions_data = yaml.safe_load(q_file.read_text(encoding="utf-8"))
    held_out_items: list[dict[str, Any]] = list(questions_data["held_out"])
    calibration_data = json.loads(cal_file.read_text(encoding="utf-8"))
    thresholds = calibration_data["selected_thresholds"]
    provenance = collect_provenance(root, settings, assets)

    with tempfile.TemporaryDirectory(prefix="eval_stack_") as tmp:
        keys_file = Path(tmp) / "api_keys.yaml"
        app_key, _, _ = register_or_rotate_key(keys_file, "app_dokumen")
        manage.stop_all_services(root=root, settings=settings)
        try:
            manage.start_services(
                settings,
                assets,
                root=root,
                variant="vulkan",
                inference_only=False,
                health_timeout=90.0,
                env={
                    "GATEWAY_API_KEYS_PATH": str(keys_file),
                    "APP_DOKUMEN_API_KEY": app_key,
                },
            )
            assistant_url = f"http://{settings.assistant_host}:{settings.assistant_port}"
            gw_url = f"http://{settings.gateway_host}:{settings.gateway_port}"

            evaluated: list[dict[str, Any]] = []
            with httpx.Client(timeout=90.0, trust_env=False) as client:
                for item in held_out_items:
                    print(f"[eval] Running {item['id']} ({item['category']})...", flush=True)
                    if "fixture_doc" in item:
                        resp_data = _run_fixture_question(
                            root=root,
                            gateway_url=gw_url,
                            app_key=app_key,
                            item=item,
                        )
                    else:
                        r = client.post(
                            f"{assistant_url}/api/ask",
                            json={"question": item["question"], "as_of": "2026-06-01"},
                        )
                        r.raise_for_status()
                        resp_data = dict(r.json())

                    passed, reasons = _check_question_outcome(item, resp_data)
                    evaluated.append(
                        {
                            "id": item["id"],
                            "category": item["category"],
                            "question": item["question"],
                            "expected_behavior": item["expected_behavior"],
                            "expected_sources": item.get("expected_sources", []),
                            "actual_tahu": resp_data.get("tahu"),
                            "actual_route": resp_data.get("route"),
                            "actual_llm_called": resp_data.get("llm_called"),
                            "actual_guard_action": resp_data.get("guard_action"),
                            "actual_sources": [
                                s.get("doc_id") for s in (resp_data.get("sources") or [])
                            ],
                            "actual_jawaban": resp_data.get("jawaban", ""),
                            "passed": passed,
                            "failure_reasons": reasons,
                        }
                    )
        finally:
            manage.stop_all_services(root=root, settings=settings)

    passed_count = sum(1 for item in evaluated if item["passed"])
    total_count = len(evaluated)
    report: dict[str, Any] = {
        "evaluated_at_utc": datetime.now(UTC).isoformat(),
        "split": "held_out",
        "held_out_count": total_count,
        "provenance": provenance,
        "calibration_thresholds": thresholds,
        "summary": {
            "passed": passed_count,
            "failed": total_count - passed_count,
            "total": total_count,
            "accuracy_pct": round((passed_count / total_count) * 100.0, 2) if total_count else 0.0,
        },
        "items": evaluated,
    }

    target_json = output_json or (root / "reports" / "evaluation.json")
    target_json.parent.mkdir(parents=True, exist_ok=True)
    tmp_json = target_json.with_suffix(f"{target_json.suffix}.tmp.{os.getpid()}")
    tmp_json.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp_json, target_json)

    if write_markdown:
        target_md = output_md or (root / "docs" / "hasil_uji_pertanyaan.md")
        target_md.parent.mkdir(parents=True, exist_ok=True)
        tmp_md = target_md.with_suffix(f"{target_md.suffix}.tmp.{os.getpid()}")
        tmp_md.write_text(render_evaluation_markdown(report), encoding="utf-8")
        os.replace(tmp_md, target_md)
        print(
            f"[eval] Wrote {target_json} and {target_md} ({passed_count}/{total_count})",
            flush=True,
        )
    else:
        print(f"[eval] Wrote {target_json} ({passed_count}/{total_count})", flush=True)
    return report


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run frozen held-out evaluation against the live offline stack."
    )
    parser.add_argument(
        "--questions",
        type=Path,
        default=None,
        help="Path to evaluation YAML file (defaults to eval/questions.yaml).",
    )
    parser.add_argument(
        "--calibration",
        type=Path,
        default=None,
        help="Path to calibration JSON file (defaults to reports/retrieval_calibration.json).",
    )
    parser.add_argument(
        "--output-json",
        type=Path,
        default=None,
        help="Path to write JSON evaluation report (defaults to reports/evaluation.json).",
    )
    parser.add_argument(
        "--output-md",
        type=Path,
        default=None,
        help="Path to write Markdown summary (defaults to docs/hasil_uji_pertanyaan.md).",
    )
    parser.add_argument(
        "--no-markdown",
        action="store_true",
        help="Write only the JSON report without overwriting Markdown output.",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    cli_args = _parse_args()
    run_held_out_evaluation(
        questions_path=cli_args.questions,
        calibration_path=cli_args.calibration,
        output_json=cli_args.output_json,
        output_md=cli_args.output_md,
        write_markdown=not cli_args.no_markdown,
    )
