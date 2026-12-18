"""Office Document Assistant Service on :8001 (F10).

Architectural invariants:
- ARCH-002: Never imports `src.gateway` or connects to `:8081`/`:8082`; all chat and
  embedding requests go over HTTP to Gateway `:8000` using server-side `APP_DOKUMEN_API_KEY`.
- ARCH-005 / ADR-006: Questions asking for indicator achievements (`I1`-`I5` / `capaian`)
  bypass the LLM completely and are answered deterministically from `calculator.py`.
- Security: `APP_DOKUMEN_API_KEY` stays strictly server-side and is NEVER returned in any
  API response or browser bundle.
- Offline: FastAPI CDN docs (`/docs`, `/redoc`) are disabled (`0% CDN`).
"""

from __future__ import annotations

import hmac
import json
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from src.assistant.calculator import (
    IndicatorResult,
    calculate_indicators,
    write_indicator_report,
)
from src.assistant.governance import load_governed_documents
from src.assistant.guard import CitedSource, answer_from_retrieval
from src.assistant.llm_client import ChatClient, GatewayChatClient
from src.assistant.outbox import OutboxStore, sync_outbox
from src.assistant.retrieval import (
    EmbeddingClient,
    GatewayEmbeddingClient,
    PersistentHybridIndex,
    ThresholdConfig,
    load_calibrated_thresholds,
)
from src.common.config import AppSettings, get_project_root, load_app_settings
from src.common.logging_utils import read_jsonl_tail_lines

_INDICATOR_CODE_RE = re.compile(r"\b(I[1-5])\b", re.IGNORECASE)
_CALC_INTENT_KEYWORDS = (
    "capaian",
    "indikator.csv",
    "hasil indikator",
    "hasil perhitungan",
    "nilai capaian",
    "status indikator",
    "tidak memiliki nilai",
)
_DOC_POLICY_KEYWORDS = (
    "d01",
    "d02",
    "d04",
    "memo",
    "dibatasi",
    "boleh",
    "definisi",
    "cara menghitung",
    "aturan",
    "pedoman",
)


@dataclass(frozen=True)
class IndicatorIntent:
    """Detected deterministic indicator-calculator intent for a user question."""

    matched: bool
    codes: list[str]


def detect_indicator_intent(question: str) -> IndicatorIntent:
    """Route indicator achievement/status questions to `calculator.py` instead of the LLM.

    Policy/definition questions (e.g. "Apa definisi I2?", "Bagaimana aturan I3?",
    "Apakah capaian di atas 100% boleh dibatasi?", "sesuai memo D04") stay on the
    RAG + LLM document pipeline so they are answered from `D02`/`D03`/`D04`.
    """
    q_lower = question.lower()
    codes = sorted({m.upper() for m in _INDICATOR_CODE_RE.findall(question)})
    has_calc_kw = any(kw in q_lower for kw in _CALC_INTENT_KEYWORDS)
    mentions_csv = "indikator.csv" in q_lower
    mentions_doc_policy = any(kw in q_lower for kw in _DOC_POLICY_KEYWORDS)

    # Explicit CSV reference always routes to calculator
    if mentions_csv:
        return IndicatorIntent(matched=True, codes=codes or ["I1", "I2", "I3", "I4", "I5"])

    # Specific indicator code(s) + achievement/value/status keywords -> calculator
    if codes and has_calc_kw:
        return IndicatorIntent(matched=True, codes=codes)

    # General "berapa capaian ..." / "hasil indikator" without policy-rule wording -> all indicators
    if has_calc_kw and not mentions_doc_policy and ("indikator" in q_lower or "berapa" in q_lower):
        return IndicatorIntent(matched=True, codes=codes or ["I1", "I2", "I3", "I4", "I5"])

    return IndicatorIntent(matched=False, codes=[])


def _format_indicator_line(item: IndicatorResult) -> str:
    capaian_str = f"{float(item.capaian_rounded):.2f}%" if item.capaian_rounded is not None else "null"
    if item.status == "terhitung":
        nilai_str = (
            f"{float(item.nilai_dasar_rounded):.2f}"
            if item.nilai_dasar_rounded is not None
            else "-"
        )
        target_str = f"{float(item.target_berlaku):g}" if item.target_berlaku is not None else "-"
        return (
            f"- {item.kode}: capaian {capaian_str} (status: {item.status}; "
            f"nilai dasar {nilai_str}, target berlaku {target_str})"
        )
    if item.status == "rumus belum disahkan":
        nilai_str = f"{float(item.nilai_dasar):g}" if item.nilai_dasar is not None else "-"
        return (
            f"- {item.kode}: capaian null (status: {item.status}; "
            f"nilai dasar {nilai_str} per 1.000 penduduk tetap dicatat, arah: {item.arah})"
        )
    return f"- {item.kode}: capaian null (status: {item.status})"


def _build_calculator_response(
    codes: list[str],
    *,
    csv_path: Path,
    rules_path: Path,
) -> dict[str, Any]:
    report = calculate_indicators(csv_path=csv_path, rules_path=rules_path)
    by_code = report.by_code()
    selected = [by_code[c] for c in codes if c in by_code]
    if not selected:
        selected = report.results

    lines = [
        "Hasil perhitungan indikator deterministik (kode Python Decimal, bukan oleh LLM):",
        *(_format_indicator_line(item) for item in selected),
    ]

    # Collect unique sources across selected indicators
    seen_files: set[str] = set()
    sources: list[dict[str, Any]] = []
    for item in selected:
        for fname in item.sumber:
            if fname in seen_files:
                continue
            seen_files.add(fname)
            if fname == "indikator.csv":
                doc_id = "indikator.csv"
                status = "aktif"
                status_label = "DATA CSV"
            else:
                doc_id = fname.split("_", 1)[0].upper()
                status = "aktif"
                status_label = "AKTIF"
            sources.append(
                {
                    "doc_id": doc_id,
                    "file_name": fname,
                    "status": status,
                    "status_label": status_label,
                    "dicabut_oleh": None,
                }
            )

    source_summary = ", ".join(s["file_name"] for s in sources)
    jawaban = "\n".join(lines) + f"\n\nSumber: {source_summary}"

    return {
        "tahu": True,
        "route": "calculator",
        "jawaban": jawaban,
        "sources": sources,
        "llm_called": False,
        "guard_action": "calculator_routed",
        "as_of_used": None,
        "retrieved_chunks": [],
        "indicators": [item.to_report_record() for item in selected],
    }


def _read_jsonl_tail(path: Path, limit: int = 20) -> list[dict[str, Any]]:
    lines = read_jsonl_tail_lines(path, max_lines=limit)
    entries: list[dict[str, Any]] = []
    for raw in lines:
        raw = raw.strip()
        if not raw:
            continue
        try:
            obj = json.loads(raw)
            if isinstance(obj, dict):
                entries.append(obj)
        except ValueError:
            continue
    return entries


class _AssistantRateLimiter:
    """Lightweight per-IP token bucket for `:8001` without importing `src.gateway` (ARCH-002)."""

    def __init__(self, requests_per_minute: int) -> None:
        self.capacity = float(max(1, requests_per_minute))
        self.refill_per_sec = self.capacity / 60.0
        self._lock = threading.Lock()
        self._buckets: dict[str, tuple[float, float]] = {}

    def allow(self, key: str) -> tuple[bool, int]:
        now = time.monotonic()
        with self._lock:
            tokens, last = self._buckets.get(key, (self.capacity, now))
            tokens = min(self.capacity, tokens + max(0.0, now - last) * self.refill_per_sec)
            if tokens < 1.0:
                self._buckets[key] = (tokens, now)
                wait_sec = max(1, int((1.0 - tokens) / self.refill_per_sec) + 1)
                return False, wait_sec
            self._buckets[key] = (tokens - 1.0, now)
            return True, 0


_CSRF_SIMPLE_CONTENT_TYPES = (
    "application/x-www-form-urlencoded",
    "multipart/form-data",
    "text/plain",
)


class AskRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    as_of: date | None = None
    include_review: bool = False


class SyncRequest(BaseModel):
    resume: bool = False


def create_assistant_app(
    *,
    settings: AppSettings | None = None,
    root: Path | None = None,
    docs_dir: Path | None = None,
    inbox_dir: Path | None = None,
    manifest_path: Path | None = None,
    csv_path: Path | None = None,
    rules_path: Path | None = None,
    index_dir: Path | None = None,
    outbox_db_path: Path | None = None,
    report_path: Path | None = None,
    calibration_path: Path | None = None,
    security_log_path: Path | None = None,
    audit_log_path: Path | None = None,
    static_dir: Path | None = None,
    embed_client: EmbeddingClient | None = None,
    chat_client: ChatClient | None = None,
    gateway_http_client: httpx.Client | None = None,
    mock_api_http_client: httpx.Client | None = None,
) -> FastAPI:
    """Build the FastAPI Document Assistant service (`:8001`)."""
    app_root = root or get_project_root()
    cfg = settings or load_app_settings()

    _docs_dir = docs_dir or (app_root / "data" / "dokumen")
    _inbox_dir = inbox_dir if inbox_dir is not None else (app_root / "var" / "inbox")
    _manifest_path = manifest_path or (app_root / "config" / "documents_manifest.yaml")
    _csv_path = csv_path or (app_root / "data" / "indikator.csv")
    _rules_path = rules_path or (app_root / "config" / "indicator_rules.yaml")
    _index_dir = index_dir or (app_root / "var" / "index")
    _outbox_db = outbox_db_path or (app_root / "var" / "outbox.sqlite")
    _report_path = report_path or (app_root / "reports" / "hasil_indikator.json")
    _calibration_path = calibration_path or (app_root / "reports" / "retrieval_calibration.json")
    _security_log = security_log_path or (app_root / "logs" / "security_warnings.jsonl")
    _audit_log = audit_log_path or (app_root / "logs" / "gateway_audit.jsonl")
    _static_dir = static_dir or (app_root / "src" / "assistant" / "static")

    gw_url = cfg.gateway_base_url.rstrip("/")
    mock_url = cfg.mock_api_base_url.rstrip("/")
    api_key = cfg.app_dokumen_api_key.strip()

    def _get_embed_client() -> EmbeddingClient:
        if embed_client is not None:
            return embed_client
        if not api_key:
            raise HTTPException(
                status_code=503,
                detail="APP_DOKUMEN_API_KEY belum dikonfigurasi di sisi server.",
            )
        return GatewayEmbeddingClient(gw_url, api_key)

    def _get_chat_client() -> ChatClient:
        if chat_client is not None:
            return chat_client
        if not api_key:
            raise HTTPException(
                status_code=503,
                detail="APP_DOKUMEN_API_KEY belum dikonfigurasi di sisi server.",
            )
        return GatewayChatClient(gw_url, api_key)

    def _get_thresholds() -> ThresholdConfig:
        if _calibration_path.is_file():
            return load_calibrated_thresholds(_calibration_path)
        return ThresholdConfig(tau_dense=0.50, tau_bm25=0.50)

    state: dict[str, Any] = {"index": None}

    def _ensure_index(*, rebuild: bool = False) -> PersistentHybridIndex:
        if state["index"] is not None and not rebuild:
            return state["index"]
        emb = _get_embed_client()
        idx = PersistentHybridIndex.build_or_load(
            docs_dir=_docs_dir,
            inbox_dir=_inbox_dir,
            index_dir=_index_dir,
            embed_client=emb,
            manifest_path=_manifest_path,
            security_log_path=_security_log,
            rebuild=rebuild,
        )
        state["index"] = idx
        return idx

    app = FastAPI(
        title="Tata Office Document Assistant",
        version="1.0.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    allowed_origins = {
        f"http://127.0.0.1:{cfg.assistant_port}",
        f"http://localhost:{cfg.assistant_port}",
        "http://testserver",
    }
    assistant_token = cfg.assistant_api_token.strip()
    ask_rate_limiter = _AssistantRateLimiter(cfg.assistant_rate_limit_rpm)

    @app.middleware("http")
    async def security_guard_middleware(request: Request, call_next: Any) -> Any:
        path = request.url.path
        if path.startswith("/api/"):
            # 1. Optional server-configured Assistant API token check (BUG-01)
            if assistant_token:
                supplied = (request.headers.get("x-assistant-token") or "").strip()
                if not supplied:
                    auth_hdr = (request.headers.get("authorization") or "").strip()
                    scheme, _, tok = auth_hdr.partition(" ")
                    if scheme.lower() == "bearer":
                        supplied = tok.strip()
                if not supplied or not hmac.compare_digest(supplied, assistant_token):
                    return JSONResponse(
                        status_code=401,
                        content={"detail": "Autentikasi asisten diperlukan."},
                    )

            # 2. CSRF protection for state-changing POST/PUT/DELETE requests (BUG-01)
            if request.method in {"POST", "PUT", "DELETE", "PATCH"}:
                sec_fetch_site = (request.headers.get("sec-fetch-site") or "").strip().lower()
                if sec_fetch_site == "cross-site":
                    return JSONResponse(
                        status_code=403,
                        content={"detail": "Permintaan lintas-origin ditolak (CSRF)."},
                    )
                origin = (request.headers.get("origin") or "").strip()
                if origin:
                    parsed = urlparse(origin)
                    norm_origin = f"{parsed.scheme}://{parsed.netloc}".lower()
                    if norm_origin not in allowed_origins:
                        return JSONResponse(
                            status_code=403,
                            content={"detail": "Origin tidak diizinkan (CSRF)."},
                        )
                content_type = (request.headers.get("content-type") or "").split(";")[0].strip().lower()
                if content_type in _CSRF_SIMPLE_CONTENT_TYPES:
                    return JSONResponse(
                        status_code=415,
                        content={"detail": "Content-Type harus application/json."},
                    )

            # 3. Rate limiting on heavy compute endpoints (/api/ask, /api/ask/stream, /api/reindex)
            if path in {"/api/ask", "/api/ask/stream", "/api/reindex"} and request.method == "POST":
                client_ip = request.client.host if request.client else "unknown"
                allowed, retry_after = ask_rate_limiter.allow(f"{client_ip}:{path}")
                if not allowed:
                    return JSONResponse(
                        status_code=429,
                        headers={"Retry-After": str(retry_after)},
                        content={"detail": "Terlalu banyak permintaan; coba lagi sebentar."},
                    )

        return await call_next(request)

    @app.get("/health")
    def health() -> dict[str, Any]:
        idx: PersistentHybridIndex | None = state["index"]
        return {
            "status": "ok",
            "service": "assistant",
            "port": cfg.assistant_port,
            "gateway_configured": bool(api_key or (embed_client and chat_client)),
            "index_loaded": idx is not None,
            "index_chunks": len(idx.chunks) if idx is not None else 0,
        }

    @app.post("/api/ask")
    def api_ask(req: AskRequest) -> dict[str, Any]:
        # 1. Deterministic indicator intent routing (NEVER calls LLM for CSV numbers!)
        intent = detect_indicator_intent(req.question)
        if intent.matched:
            return _build_calculator_response(
                intent.codes,
                csv_path=_csv_path,
                rules_path=_rules_path,
            )

        # 2. Grounded document Q&A pipeline (F07 + F08)
        emb = _get_embed_client()
        chat = _get_chat_client()
        idx = _ensure_index(rebuild=False)
        thresholds = _get_thresholds()

        retrieval = idx.search(
            req.question,
            embed_client=emb,
            thresholds=thresholds,
            as_of=req.as_of,
            include_review=req.include_review,
        )
        answer = answer_from_retrieval(req.question, retrieval, chat_client=chat)

        def _serialize_source(s: CitedSource) -> dict[str, Any]:
            return {
                "doc_id": s.doc_id,
                "file_name": s.file_name,
                "status": s.status,
                "status_label": s.status_label,
                "dicabut_oleh": s.dicabut_oleh,
            }

        return {
            "tahu": answer.tahu,
            "route": "rag",
            "jawaban": answer.jawaban,
            "sources": [_serialize_source(s) for s in answer.sources],
            "llm_called": answer.llm_called,
            "guard_action": answer.guard_action,
            "as_of_used": req.as_of.isoformat() if req.as_of else date.today().isoformat(),
            "include_review_used": req.include_review,
            "retrieval_gate": {
                "passed": retrieval.passed_gate,
                "tau_dense": retrieval.tau_dense,
                "tau_bm25": retrieval.tau_bm25,
                "top_dense_score": retrieval.top_raw_cosine,
                "top_bm25_score": retrieval.top_raw_bm25,
                "top_raw_doc_id": retrieval.top_raw_doc_id,
            },
            "retrieved_chunks": [
                {
                    "chunk_id": item.chunk.chunk_id,
                    "doc_id": item.chunk.doc_id,
                    "file_name": item.chunk.file_name,
                    "status": item.chunk.status,
                    "status_label": item.chunk.status_label,
                    "line_start": item.chunk.line_start,
                    "line_end": item.chunk.line_end,
                    "text": item.chunk.text,
                    "dense_score": item.cosine_score,
                    "bm25_score": item.bm25_score,
                    "rrf_score": item.rrf_score,
                }
                for item in retrieval.results
            ],
            "indicators": [],
        }

    @app.post("/api/ask/stream")
    def api_ask_stream(req: AskRequest) -> StreamingResponse:
        """Stream ordered pipeline stage progress via SSE; commit answer ONLY after guard.py (F16)."""

        def _sse(event: str, payload: dict[str, Any]) -> str:
            return f"event: {event}\ndata: {json.dumps(payload, ensure_ascii=False)}\n\n"

        def _generate() -> Iterator[str]:
            t_gov0 = time.perf_counter()
            intent = detect_indicator_intent(req.question)
            if intent.matched:
                gov_ms = round((time.perf_counter() - t_gov0) * 1000.0, 2)
                yield _sse(
                    "stage",
                    {
                        "stage": "governance_filter",
                        "label": "Deteksi rute deterministik indikator",
                        "status": "done",
                        "elapsed_ms": gov_ms,
                    },
                )
                t_calc0 = time.perf_counter()
                calc_payload = _build_calculator_response(
                    intent.codes,
                    csv_path=_csv_path,
                    rules_path=_rules_path,
                )
                calc_ms = round((time.perf_counter() - t_calc0) * 1000.0, 2)
                yield _sse(
                    "stage",
                    {
                        "stage": "calculator_route",
                        "label": "Perhitungan Decimal indikator.csv (LLM=0)",
                        "status": "done",
                        "elapsed_ms": calc_ms,
                    },
                )
                yield _sse(
                    "stage",
                    {
                        "stage": "citation_number_guard",
                        "label": "Validasi deterministik selesai",
                        "status": "done",
                        "elapsed_ms": 0.0,
                    },
                )
                yield _sse("final", {"response": calc_payload})
                return

            yield _sse(
                "stage",
                {
                    "stage": "governance_filter",
                    "label": "Menyiapkan indeks & filter governance",
                    "status": "running",
                },
            )
            emb = _get_embed_client()
            chat = _get_chat_client()
            idx = _ensure_index(rebuild=False)
            thresholds = _get_thresholds()
            gov_ms = round((time.perf_counter() - t_gov0) * 1000.0, 2)
            yield _sse(
                "stage",
                {
                    "stage": "governance_filter",
                    "label": "Filter governance & indeks siap",
                    "status": "done",
                    "elapsed_ms": gov_ms,
                },
            )

            t_ret0 = time.perf_counter()
            yield _sse(
                "stage",
                {
                    "stage": "hybrid_retrieval",
                    "label": "Pencarian hybrid BM25 + bge-m3",
                    "status": "running",
                },
            )
            retrieval = idx.search(
                req.question,
                embed_client=emb,
                thresholds=thresholds,
                as_of=req.as_of,
                include_review=req.include_review,
            )
            ret_ms = round((time.perf_counter() - t_ret0) * 1000.0, 2)
            yield _sse(
                "stage",
                {
                    "stage": "hybrid_retrieval",
                    "label": f"Kandidat diambil ({len(retrieval.results)} potongan)",
                    "status": "done",
                    "elapsed_ms": ret_ms,
                },
            )

            t_gen0 = time.perf_counter()
            if retrieval.passed_gate and retrieval.results:
                yield _sse(
                    "stage",
                    {
                        "stage": "llm_generation",
                        "label": "Menyusun jawaban terstruktur (:8000)",
                        "status": "running",
                    },
                )
            else:
                yield _sse(
                    "stage",
                    {
                        "stage": "llm_generation",
                        "label": "Lewati LLM (di bawah ambang relevansi)",
                        "status": "skipped",
                        "elapsed_ms": 0.0,
                    },
                )

            answer = answer_from_retrieval(req.question, retrieval, chat_client=chat)
            gen_ms = round((time.perf_counter() - t_gen0) * 1000.0, 2)
            if answer.llm_called:
                yield _sse(
                    "stage",
                    {
                        "stage": "llm_generation",
                        "label": "Draf jawaban diterima dari Gateway",
                        "status": "done",
                        "elapsed_ms": gen_ms,
                    },
                )

            yield _sse(
                "stage",
                {
                    "stage": "citation_number_guard",
                    "label": f"Validasi sitasi & angka ({answer.guard_action})",
                    "status": "done",
                    "elapsed_ms": 0.0,
                },
            )

            final_payload = {
                "tahu": answer.tahu,
                "route": "rag",
                "jawaban": answer.jawaban,
                "sources": [
                    {
                        "doc_id": s.doc_id,
                        "file_name": s.file_name,
                        "status": s.status,
                        "status_label": s.status_label,
                        "dicabut_oleh": s.dicabut_oleh,
                    }
                    for s in answer.sources
                ],
                "llm_called": answer.llm_called,
                "guard_action": answer.guard_action,
                "as_of_used": req.as_of.isoformat() if req.as_of else date.today().isoformat(),
                "include_review_used": req.include_review,
                "retrieval_gate": {
                    "passed": retrieval.passed_gate,
                    "tau_dense": retrieval.tau_dense,
                    "tau_bm25": retrieval.tau_bm25,
                    "top_dense_score": retrieval.top_raw_cosine,
                    "top_bm25_score": retrieval.top_raw_bm25,
                    "top_raw_doc_id": retrieval.top_raw_doc_id,
                },
                "retrieved_chunks": [
                    {
                        "chunk_id": item.chunk.chunk_id,
                        "doc_id": item.chunk.doc_id,
                        "file_name": item.chunk.file_name,
                        "status": item.chunk.status,
                        "status_label": item.chunk.status_label,
                        "line_start": item.chunk.line_start,
                        "line_end": item.chunk.line_end,
                        "text": item.chunk.text,
                        "dense_score": item.cosine_score,
                        "bm25_score": item.bm25_score,
                        "rrf_score": item.rrf_score,
                    }
                    for item in retrieval.results
                ],
                "indicators": [],
            }
            yield _sse("final", {"response": final_payload})

        return StreamingResponse(
            _generate(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/governance")
    def api_governance() -> dict[str, Any]:
        snapshot = load_governed_documents(
            docs_dir=_docs_dir,
            inbox_dir=_inbox_dir,
            manifest_path=_manifest_path,
            security_log_path=None,  # read-only scan; don't duplicate warning rows on GET
        )
        return {
            "documents": [
                {
                    "doc_id": d.doc_id,
                    "file_name": d.file_name,
                    "jenis": d.jenis,
                    "status": d.status,
                    "status_label": d.status_label,
                    "berlaku_mulai": d.berlaku_mulai.isoformat() if d.berlaku_mulai else None,
                    "dicabut_oleh": d.dicabut_oleh,
                    "mencabut": list(d.mencabut),
                    "had_html_comments": d.sanitization.removed_comments_count > 0,
                    "html_comments_removed": d.sanitization.removed_comments_count,
                    "zero_width_removed": d.sanitization.removed_zero_width_count,
                    "injection_warnings": list(d.sanitization.injection_warnings),
                }
                for d in snapshot.documents
            ],
            "diffs": [
                {
                    "doc_id": df.doc_id,
                    "file_name": df.file_name,
                    "kind": df.kind,
                    "detail": df.detail,
                }
                for df in snapshot.diffs
            ],
            "security_warnings": _read_jsonl_tail(_security_log, limit=20),
        }

    @app.post("/api/reindex")
    def api_reindex() -> dict[str, Any]:
        emb = _get_embed_client()
        idx = PersistentHybridIndex.build_or_load(
            docs_dir=_docs_dir,
            inbox_dir=_inbox_dir,
            index_dir=_index_dir,
            embed_client=emb,
            manifest_path=_manifest_path,
            security_log_path=_security_log,
            rebuild=True,
        )
        state["index"] = idx
        snapshot = load_governed_documents(
            docs_dir=_docs_dir,
            inbox_dir=_inbox_dir,
            manifest_path=_manifest_path,
            security_log_path=None,
        )
        return {
            "status": "ok",
            "total_chunks": len(idx.chunks),
            "documents_count": len(snapshot.documents),
            "perlu_review_docs": [
                d.file_name for d in snapshot.documents if d.status == "perlu_review"
            ],
            "diffs": [
                {
                    "doc_id": df.doc_id,
                    "file_name": df.file_name,
                    "kind": df.kind,
                    "detail": df.detail,
                }
                for df in snapshot.diffs
            ],
        }

    @app.get("/api/indicators")
    def api_indicators() -> dict[str, Any]:
        # Strictly read-only HTTP GET (BUG-09): no disk writes or DB creation on GET
        report = calculate_indicators(csv_path=_csv_path, rules_path=_rules_path)
        rows = OutboxStore(_outbox_db).list_rows() if _outbox_db.is_file() else []
        return {
            **report.to_report_dict(),
            "outbox": [r.to_dict() for r in rows],
        }

    @app.post("/api/outbox/sync")
    def api_outbox_sync(req: SyncRequest | None = None) -> dict[str, Any]:
        resume = req.resume if req is not None else False
        store = OutboxStore(_outbox_db)
        active_periode: str | None = None
        active_revisi: int | None = None
        if not resume:
            report = calculate_indicators(csv_path=_csv_path, rules_path=_rules_path)
            write_indicator_report(report, _report_path)
            store.enqueue_report(report)
            active_periode = report.periode
            active_revisi = report.revisi

        summary = sync_outbox(
            store,
            api_base_url=mock_url,
            active_periode=active_periode,
            active_revisi=active_revisi,
            http_client=mock_api_http_client,
        )
        return summary.to_dict()

    @app.post("/api/security/probe")
    def api_security_probe() -> dict[str, Any]:
        """Server-side Gateway 401/200 probe. NEVER returns `app_dokumen_api_key`."""
        owns_client = gateway_http_client is None
        client = gateway_http_client or httpx.Client(timeout=5.0, trust_env=False)
        try:
            t0 = time.perf_counter()
            r_no_key = client.post(f"{gw_url}/v1/chat/completions", json={"messages": []})
            ms_no_key = round((time.perf_counter() - t0) * 1000.0, 2)

            t1 = time.perf_counter()
            r_bad_key = client.get(
                f"{gw_url}/v1/models",
                headers={"Authorization": "Bearer invalid-probe-key"},
            )
            ms_bad_key = round((time.perf_counter() - t1) * 1000.0, 2)

            valid_status: int | None = None
            ms_valid: float | None = None
            valid_ok = False
            if api_key:
                t2 = time.perf_counter()
                r_valid = client.get(
                    f"{gw_url}/v1/models",
                    headers={"Authorization": f"Bearer {api_key}"},
                )
                ms_valid = round((time.perf_counter() - t2) * 1000.0, 2)
                valid_status = r_valid.status_code
                valid_ok = valid_status == 200
        except httpx.HTTPError as exc:
            raise HTTPException(
                status_code=502,
                detail="Gateway tidak dapat dijangkau saat probe.",
            ) from exc
        finally:
            if owns_client:
                client.close()

        return {
            "gateway_url": gw_url,
            "server_key_configured": bool(api_key),
            "probes": {
                "without_key": {
                    "endpoint": "POST /v1/chat/completions",
                    "status_code": r_no_key.status_code,
                    "passed": r_no_key.status_code == 401,
                    "latency_ms": ms_no_key,
                },
                "invalid_key": {
                    "endpoint": "GET /v1/models",
                    "status_code": r_bad_key.status_code,
                    "passed": r_bad_key.status_code == 401,
                    "latency_ms": ms_bad_key,
                },
                "valid_server_key": {
                    "endpoint": "GET /v1/models",
                    "status_code": valid_status,
                    "passed": valid_ok,
                    "latency_ms": ms_valid,
                },
            },
            "all_passed": (r_no_key.status_code == 401 and r_bad_key.status_code == 401 and valid_ok),
        }

    @app.get("/api/telemetry")
    def api_telemetry() -> dict[str, Any]:
        """Aggregate Gateway telemetry, port health, and prompt-free audit log tail."""
        owns_gw = gateway_http_client is None
        gw_client = gateway_http_client or httpx.Client(timeout=5.0, trust_env=False)
        owns_mock = mock_api_http_client is None
        mock_client = mock_api_http_client or httpx.Client(timeout=3.0, trust_env=False)

        gateway_health: dict[str, Any] = {"ok": False}
        gateway_telemetry: dict[str, Any] | None = None
        mock_api_status: dict[str, Any] = {"ok": False, "stored_count": None}

        try:
            try:
                rh = gw_client.get(f"{gw_url}/health")
                gateway_health = {
                    "ok": rh.status_code == 200,
                    "status_code": rh.status_code,
                    "body": rh.json() if rh.status_code == 200 else None,
                }
            except (httpx.HTTPError, ValueError):
                gateway_health = {"ok": False, "error": "gateway_unreachable"}

            if api_key:
                try:
                    rt = gw_client.get(
                        f"{gw_url}/v1/telemetry",
                        headers={"Authorization": f"Bearer {api_key}"},
                    )
                    if rt.status_code == 200:
                        gateway_telemetry = rt.json()
                except (httpx.HTTPError, ValueError):
                    gateway_telemetry = None

            try:
                rm = mock_client.get(f"{mock_url}/")
                if rm.status_code == 200 and isinstance(rm.json(), list):
                    mock_api_status = {"ok": True, "stored_count": len(rm.json())}
            except (httpx.HTTPError, ValueError):
                mock_api_status = {"ok": False, "stored_count": None, "error": "mock_api_unreachable"}
        finally:
            if owns_gw:
                gw_client.close()
            if owns_mock:
                mock_client.close()

        return {
            "ports": {
                "gateway": {"port": cfg.gateway_port, "ok": bool(gateway_health.get("ok"))},
                "assistant": {"port": cfg.assistant_port, "ok": True},
                "api_tiruan": {"port": 8099, "ok": bool(mock_api_status.get("ok"))},
                "llama_chat": {
                    "port": cfg.llama_chat_port,
                    "ok": bool(
                        gateway_telemetry
                        and (gateway_telemetry.get("processes") or {})
                        .get("llama_chat", {})
                        .get("alive")
                    ),
                },
                "llama_embed": {
                    "port": cfg.llama_embed_port,
                    "ok": bool(
                        gateway_telemetry
                        and (gateway_telemetry.get("processes") or {})
                        .get("llama_embed", {})
                        .get("alive")
                    ),
                },
            },
            "gateway_health": gateway_health,
            "gateway_telemetry": gateway_telemetry,
            "mock_api": mock_api_status,
            "audit_log_tail": _read_jsonl_tail(_audit_log, limit=20),
        }

    # Static UI serving (F11 compiled bundle in src/assistant/static/)
    index_html = _static_dir / "index.html"
    if _static_dir.is_dir() and index_html.is_file():
        assets_dir = _static_dir / "assets"
        if assets_dir.is_dir():
            app.mount("/assets", StaticFiles(directory=str(assets_dir)), name="assets")
        fonts_dir = _static_dir / "fonts"
        if fonts_dir.is_dir():
            app.mount("/fonts", StaticFiles(directory=str(fonts_dir)), name="fonts")

        @app.get("/", include_in_schema=False)
        def serve_ui_root() -> FileResponse:
            return FileResponse(index_html)
    else:

        @app.get("/", include_in_schema=False)
        def serve_api_root() -> JSONResponse:
            return JSONResponse(
                {
                    "service": "Tata Office Document Assistant",
                    "ui_built": False,
                    "endpoints": [
                        "/health",
                        "/api/ask",
                        "/api/governance",
                        "/api/reindex",
                        "/api/indicators",
                        "/api/outbox/sync",
                        "/api/security/probe",
                        "/api/telemetry",
                    ],
                }
            )

    return app


app = create_assistant_app()
