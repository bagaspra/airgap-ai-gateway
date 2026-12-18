"""Paragraph/line chunking, persistent hybrid index, RRF ordering, and absolute relevance gate (F07).

Architectural invariants (ADR-002, ADR-005, ARCH-002):
- Dense embeddings (`bge-m3`) are requested strictly over HTTP from Gateway `:8000`
  (`/v1/embeddings`) using `app_dokumen`'s Bearer API key — never via local Python
  embedding libraries or direct `:8081`/`:8082` connections.
- Governance filtering (`filter_documents_for_query`) runs BEFORE dense/BM25 ranking.
- Reciprocal Rank Fusion (RRF) is used ONLY to order candidates.
- Final candidate acceptance uses an ABSOLUTE score gate:
    `cosine >= tau_dense` OR (`bm25 >= tau_bm25` AND `has_exact_code_match`),
  calibrated exclusively on the frozen `F06` calibration set.
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import tempfile
from dataclasses import asdict, dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Protocol

import httpx
import numpy as np
import yaml
from rank_bm25 import BM25Okapi

from src.assistant.governance import (
    GovernedDocument,
    filter_documents_for_query,
    load_governed_documents,
)
from src.assistant.sanitizer import SanitizationResult
from src.common.config import DocumentsManifestConfig, get_project_root

INDEX_SCHEMA_VERSION = 1
DEFAULT_TAU_DENSE = 0.52
DEFAULT_TAU_BM25 = 0.50
DEFAULT_RRF_K = 60

_HEADING_LINE_RE = re.compile(r"^(#{1,4})\s+(.+)$")
_DEFINITION_OR_LIST_LINE_RE = re.compile(
    r"^(?:I[1-9]\d*\b|Bukti\b|Target\b|Capaian\b|Data\s+kosong\b|[-*•]\s+|\d+\.\s+)",
    re.IGNORECASE,
)
_THOUSANDS_DOT_RE = re.compile(r"(?<=\d)\.(?=\d{3}\b)")
_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_EXACT_CODE_RE = re.compile(r"\b(?:i[1-9]\d*|d0[1-9]|d\d{2,}|walidata|rth)\b", re.IGNORECASE)

_INDONESIAN_STOPWORDS = frozenset(
    {
        "apa",
        "apakah",
        "adalah",
        "atau",
        "bagaimana",
        "berapa",
        "berdasarkan",
        "dalam",
        "dan",
        "dari",
        "dengan",
        "di",
        "ini",
        "itu",
        "jika",
        "ke",
        "kapan",
        "mengapa",
        "menurut",
        "oleh",
        "pada",
        "saat",
        "secara",
        "sekarang",
        "sesuai",
        "siapa",
        "tersebut",
        "untuk",
        "yang",
    }
)


class EmbeddingClient(Protocol):
    """Protocol for dense embedding providers (Gateway HTTP client or deterministic test double)."""

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        """Return an L2-normalized `float32` matrix of shape `(len(texts), dim)`."""


class LuceneBM25(BM25Okapi):
    """BM25 with Lucene non-negative IDF `log(1 + (N - df + 0.5) / (df + 0.5))`.

    Avoids negative IDF collapse on small corpora while keeping score strictly 0.0
    for documents containing zero query terms.
    """

    def _calc_idf(self, nd: dict[str, int]) -> None:
        self.idf = {
            word: math.log(1.0 + (self.corpus_size - freq + 0.5) / (freq + 0.5))
            for word, freq in nd.items()
        }


def _l2_normalize_rows(matrix: np.ndarray) -> np.ndarray:
    arr = np.asarray(matrix, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 1e-12, norms, 1.0)
    return (arr / safe_norms).astype(np.float32)


class GatewayEmbeddingClient:
    """HTTP client calling Gateway `:8000/v1/embeddings` with `app_dokumen` Bearer key."""

    def __init__(
        self,
        gateway_base_url: str,
        api_key: str,
        *,
        model: str = "bge-m3",
        timeout_sec: float = 60.0,
        batch_size: int = 16,
        http_client: httpx.Client | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ValueError("GatewayEmbeddingClient requires a non-empty app_dokumen API key.")
        self.base_url = gateway_base_url.rstrip("/")
        self.api_key = api_key.strip()
        self.model = model
        self.timeout_sec = timeout_sec
        self.batch_size = max(1, batch_size)
        self._external_client = http_client
        self.call_count = 0
        self.embedded_texts_count = 0

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        if not texts:
            return np.zeros((0, 0), dtype=np.float32)

        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        owns_client = self._external_client is None
        client = self._external_client or httpx.Client(
            timeout=self.timeout_sec,
            trust_env=False,
        )
        all_vectors: list[list[float]] = []
        try:
            for start_idx in range(0, len(texts), self.batch_size):
                batch = texts[start_idx : start_idx + self.batch_size]
                resp = client.post(
                    f"{self.base_url}/v1/embeddings",
                    headers=headers,
                    json={"model": self.model, "input": batch},
                )
                resp.raise_for_status()
                payload = resp.json()
                items = sorted(payload.get("data", []), key=lambda item: int(item.get("index", 0)))
                if len(items) != len(batch):
                    raise RuntimeError(
                        f"Gateway returned {len(items)} embeddings for batch of {len(batch)} texts."
                    )
                for item in items:
                    all_vectors.append(item["embedding"])
                self.call_count += 1
                self.embedded_texts_count += len(batch)
        finally:
            if owns_client:
                client.close()

        return _l2_normalize_rows(np.asarray(all_vectors, dtype=np.float32))


@dataclass(frozen=True)
class DocumentChunk:
    """Indexed paragraph/line chunk carrying full governance and line provenance."""

    chunk_id: str
    doc_id: str
    file_name: str
    jenis: str
    status: str
    berlaku_mulai: str | None
    dicabut_oleh: str | None
    revoker_effective_date: str | None
    status_label: str
    heading: str
    text: str
    embed_text: str
    line_start: int
    line_end: int
    tokens: list[str]
    content_sha256: str


@dataclass(frozen=True)
class RetrievedChunk:
    """Ranked chunk that passed both governance filtering and the absolute relevance gate."""

    chunk: DocumentChunk
    cosine_score: float
    bm25_score: float
    rrf_score: float
    has_exact_code_match: bool
    matched_codes: list[str]


@dataclass(frozen=True)
class RetrievalOutcome:
    """Full retrieval output including gate verdict and diagnostic top-1 raw scores."""

    query: str
    passed_gate: bool
    results: list[RetrievedChunk]
    eligible_doc_ids: list[str]
    tau_dense: float
    tau_bm25: float
    top_raw_cosine: float
    top_raw_bm25: float
    top_raw_doc_id: str | None


@dataclass(frozen=True)
class ThresholdConfig:
    """Calibrated absolute relevance thresholds."""

    tau_dense: float = DEFAULT_TAU_DENSE
    tau_bm25: float = DEFAULT_TAU_BM25


def tokenize_for_bm25(text: str, *, drop_stopwords: bool = True) -> list[str]:
    """Normalize Indonesian numbers/percentages and tokenize preserving exact codes."""
    normalized = _THOUSANDS_DOT_RE.sub("", text.lower())
    normalized = normalized.replace("%", " persen ")
    raw_tokens = _TOKEN_RE.findall(normalized)
    if not drop_stopwords:
        return raw_tokens
    filtered = [tok for tok in raw_tokens if tok not in _INDONESIAN_STOPWORDS]
    return filtered if filtered else raw_tokens


def extract_exact_codes(text: str) -> set[str]:
    """Extract canonical domain/document/indicator codes (e.g. `i1`..`i5`, `d01`..`d05`, `walidata`, `rth`)."""
    return {m.lower() for m in _EXACT_CODE_RE.findall(text)}


def _compute_content_sha256(embed_text: str) -> str:
    return hashlib.sha256(embed_text.encode("utf-8")).hexdigest()


def chunk_governed_document(doc: GovernedDocument) -> list[DocumentChunk]:
    """Split a sanitized `GovernedDocument` into paragraph/definition-line chunks."""
    raw_lines = doc.clean_text.splitlines()
    current_heading = doc.doc_id
    chunks: list[DocumentChunk] = []

    paragraph_lines: list[tuple[int, str]] = []

    def _emit_unit(line_start: int, line_end: int, unit_text: str) -> None:
        cleaned = unit_text.strip()
        if not cleaned:
            return
        embed_text = f"[{doc.doc_id}] {current_heading}\n{cleaned}"
        tokens = tokenize_for_bm25(f"{doc.doc_id} {current_heading} {cleaned}")
        chunk_id = f"{doc.doc_id}::L{line_start}-L{line_end}"
        chunks.append(
            DocumentChunk(
                chunk_id=chunk_id,
                doc_id=doc.doc_id,
                file_name=doc.file_name,
                jenis=doc.jenis,
                status=doc.status,
                berlaku_mulai=doc.berlaku_mulai.isoformat() if doc.berlaku_mulai else None,
                dicabut_oleh=doc.dicabut_oleh,
                revoker_effective_date=(
                    doc.revoker_effective_date.isoformat()
                    if doc.revoker_effective_date
                    else None
                ),
                status_label=doc.status_label,
                heading=current_heading,
                text=cleaned,
                embed_text=embed_text,
                line_start=line_start,
                line_end=line_end,
                tokens=tokens,
                content_sha256=_compute_content_sha256(embed_text),
            )
        )

    def _flush_paragraph() -> None:
        nonlocal paragraph_lines
        if not paragraph_lines:
            return
        split_per_line = (
            doc.jenis == "definisi"
            or any(_DEFINITION_OR_LIST_LINE_RE.match(txt) for _, txt in paragraph_lines)
            or (
                len(paragraph_lines) > 1
                and all(txt.endswith((".", "!", "?")) for _, txt in paragraph_lines)
            )
        )
        if split_per_line:
            for line_no, txt in paragraph_lines:
                _emit_unit(line_no, line_no, txt)
        else:
            joined = " ".join(txt for _, txt in paragraph_lines)
            _emit_unit(paragraph_lines[0][0], paragraph_lines[-1][0], joined)
        paragraph_lines = []

    for idx, raw_line in enumerate(raw_lines, start=1):
        stripped = raw_line.strip()
        if not stripped:
            _flush_paragraph()
            continue
        heading_match = _HEADING_LINE_RE.match(stripped)
        if heading_match:
            _flush_paragraph()
            current_heading = heading_match.group(2).strip()
            continue
        paragraph_lines.append((idx, stripped))

    _flush_paragraph()

    # Fallback if a document had only a heading line and no body lines
    if not chunks and raw_lines:
        _emit_unit(1, len(raw_lines), current_heading)

    return chunks


def chunk_governed_documents(documents: list[GovernedDocument]) -> list[DocumentChunk]:
    """Chunk all governed documents in deterministic document order."""
    all_chunks: list[DocumentChunk] = []
    for doc in documents:
        all_chunks.extend(chunk_governed_document(doc))
    return all_chunks


def _atomic_write_bytes(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=f".{path.name}_", suffix=".tmp")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
        os.replace(tmp_path, path)
    except BaseException:
        if tmp_path.exists():
            tmp_path.unlink()
        raise


def load_calibrated_thresholds(report_path: Path | None = None) -> ThresholdConfig:
    """Load calibrated `(tau_dense, tau_bm25)` from `reports/retrieval_calibration.json` if present."""
    target = report_path or (get_project_root() / "reports" / "retrieval_calibration.json")
    if not target.is_file():
        return ThresholdConfig()
    raw = json.loads(target.read_text(encoding="utf-8"))
    selected = raw.get("selected_thresholds") or {}
    return ThresholdConfig(
        tau_dense=float(selected.get("tau_dense", DEFAULT_TAU_DENSE)),
        tau_bm25=float(selected.get("tau_bm25", DEFAULT_TAU_BM25)),
    )


class PersistentHybridIndex:
    """Local persistent hybrid index (`var/index/vectors.npy` + `index_meta.json` + BM25)."""

    def __init__(
        self,
        *,
        governed_documents: list[GovernedDocument],
        chunks: list[DocumentChunk],
        vectors: np.ndarray,
    ) -> None:
        if len(chunks) != vectors.shape[0]:
            raise ValueError(
                f"Chunk count ({len(chunks)}) does not match vector rows ({vectors.shape[0]})."
            )
        self.governed_documents = governed_documents
        self.chunks = chunks
        self.vectors = vectors

    @staticmethod
    def _meta_path(index_dir: Path) -> Path:
        return index_dir / "index_meta.json"

    @staticmethod
    def _vectors_path(index_dir: Path) -> Path:
        return index_dir / "vectors.npy"

    @classmethod
    def _load_disk_cache(
        cls, index_dir: Path
    ) -> tuple[list[dict[str, Any]], np.ndarray] | None:
        meta_path = cls._meta_path(index_dir)
        vec_path = cls._vectors_path(index_dir)
        if not meta_path.is_file() or not vec_path.is_file():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            if meta.get("schema_version") != INDEX_SCHEMA_VERSION:
                return None
            raw_chunks = meta.get("chunks", [])
            vectors = np.load(vec_path, allow_pickle=False)
            if not isinstance(raw_chunks, list) or len(raw_chunks) != vectors.shape[0]:
                return None
            return raw_chunks, vectors.astype(np.float32)
        except (ValueError, OSError):
            return None

    def save(self, index_dir: Path) -> None:
        """Atomically persist `index_meta.json` and `vectors.npy` to `index_dir`."""
        index_dir.mkdir(parents=True, exist_ok=True)
        meta_payload = {
            "schema_version": INDEX_SCHEMA_VERSION,
            "saved_at": datetime.now(UTC).isoformat(),
            "chunk_count": len(self.chunks),
            "embedding_dim": int(self.vectors.shape[1]) if self.vectors.ndim == 2 and len(self.chunks) else 0,
            "chunks": [asdict(c) for c in self.chunks],
        }
        _atomic_write_bytes(
            self._meta_path(index_dir),
            (json.dumps(meta_payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )

        # np.save appends .npy if given a string without .npy, so write to a BytesIO buffer first
        import io

        buf = io.BytesIO()
        np.save(buf, self.vectors.astype(np.float32), allow_pickle=False)
        _atomic_write_bytes(self._vectors_path(index_dir), buf.getvalue())

    @classmethod
    def build_or_load(
        cls,
        *,
        docs_dir: Path,
        index_dir: Path,
        embed_client: EmbeddingClient,
        inbox_dir: Path | None = None,
        manifest_path: Path | None = None,
        manifest_override: DocumentsManifestConfig | None = None,
        security_log_path: Path | None = None,
        rebuild: bool = False,
        force_reembed: bool = False,
    ) -> PersistentHybridIndex:
        """Load persisted index without re-embedding unchanged chunks, or build/update incrementally."""
        snapshot = load_governed_documents(
            docs_dir,
            inbox_dir=inbox_dir,
            manifest_path=manifest_path,
            manifest_override=manifest_override,
            security_log_path=security_log_path,
        )
        chunks = chunk_governed_documents(snapshot.documents)
        cached = None if force_reembed else cls._load_disk_cache(index_dir)

        if not chunks:
            empty_vecs = np.zeros((0, 0), dtype=np.float32)
            idx = cls(governed_documents=snapshot.documents, chunks=[], vectors=empty_vecs)
            idx.save(index_dir)
            return idx

        if cached is not None and not rebuild:
            raw_cached_chunks, cached_vectors = cached
            if len(raw_cached_chunks) == len(chunks) and all(
                raw_cached_chunks[i].get("chunk_id") == chunks[i].chunk_id
                and raw_cached_chunks[i].get("content_sha256") == chunks[i].content_sha256
                and raw_cached_chunks[i].get("status_label") == chunks[i].status_label
                for i in range(len(chunks))
            ):
                return cls(
                    governed_documents=snapshot.documents,
                    chunks=chunks,
                    vectors=cached_vectors,
                )

        # Build sha256 -> vector lookup from disk cache so unchanged chunks are NOT re-embedded
        cached_by_sha: dict[str, np.ndarray] = {}
        if cached is not None:
            raw_cached_chunks, cached_vectors = cached
            for row_idx, item in enumerate(raw_cached_chunks):
                sha = item.get("content_sha256")
                if isinstance(sha, str) and sha not in cached_by_sha:
                    cached_by_sha[sha] = cached_vectors[row_idx]

        missing_indices = [
            i for i, chunk in enumerate(chunks) if chunk.content_sha256 not in cached_by_sha
        ]
        newly_embedded: dict[int, np.ndarray] = {}
        if missing_indices:
            texts_to_embed = [chunks[i].embed_text for i in missing_indices]
            fresh_matrix = embed_client.embed_texts(texts_to_embed)
            if fresh_matrix.shape[0] != len(missing_indices):
                raise RuntimeError("Embedding client returned unexpected vector count.")
            for pos, chunk_idx in enumerate(missing_indices):
                newly_embedded[chunk_idx] = fresh_matrix[pos]

        assembled: list[np.ndarray] = []
        for i, chunk in enumerate(chunks):
            if i in newly_embedded:
                assembled.append(newly_embedded[i])
            else:
                assembled.append(cached_by_sha[chunk.content_sha256])

        # Validate consistent dimensions across cached and new vectors
        dims = {vec.shape[0] for vec in assembled}
        if len(dims) > 1:
            # Dimension changed (e.g. different embedding model) -> re-embed all cleanly
            full_matrix = embed_client.embed_texts([c.embed_text for c in chunks])
        else:
            full_matrix = _l2_normalize_rows(np.vstack(assembled))

        index = cls(
            governed_documents=snapshot.documents,
            chunks=chunks,
            vectors=full_matrix,
        )
        index.save(index_dir)
        return index

    @classmethod
    def load_from_disk_only(cls, index_dir: Path) -> PersistentHybridIndex:
        """Load a previously saved index strictly from disk (for read-only inspection)."""
        cached = cls._load_disk_cache(index_dir)
        if cached is None:
            raise FileNotFoundError(f"Valid hybrid index not found in {index_dir}.")
        raw_chunks, vectors = cached
        chunks = [DocumentChunk(**item) for item in raw_chunks]

        # Reconstruct lightweight GovernedDocument stubs from chunk metadata for filtering
        docs_by_id: dict[str, GovernedDocument] = {}
        for c in chunks:
            if c.doc_id not in docs_by_id:
                docs_by_id[c.doc_id] = GovernedDocument(
                    doc_id=c.doc_id,
                    file_name=c.file_name,
                    file_path=Path(c.file_name),
                    jenis=c.jenis,  # type: ignore[arg-type]
                    status=c.status,  # type: ignore[arg-type]
                    berlaku_mulai=date.fromisoformat(c.berlaku_mulai) if c.berlaku_mulai else None,
                    dicabut_oleh=c.dicabut_oleh,
                    revoker_effective_date=(
                        date.fromisoformat(c.revoker_effective_date)
                        if c.revoker_effective_date
                        else None
                    ),
                    mencabut=[],
                    clean_text="",
                    sanitization=SanitizationResult(
                        doc_id=c.doc_id,
                        file_name=c.file_name,
                        clean_text="",
                        removed_comments_count=0,
                        removed_zero_width_count=0,
                        injection_warnings=[],
                    ),
                    status_label=c.status_label,
                )
        return cls(
            governed_documents=list(docs_by_id.values()),
            chunks=chunks,
            vectors=vectors,
        )

    def search(
        self,
        query: str,
        *,
        embed_client: EmbeddingClient,
        top_k: int = 4,
        as_of: date | None = None,
        include_review: bool = False,
        thresholds: ThresholdConfig | None = None,
        rrf_k: int = DEFAULT_RRF_K,
    ) -> RetrievalOutcome:
        """Filter by governance, rank by Dense + BM25 RRF, and enforce absolute relevance gate."""
        cfg = thresholds or ThresholdConfig()
        clean_query = query.strip()
        if not clean_query or not self.chunks:
            return RetrievalOutcome(
                query=query,
                passed_gate=False,
                results=[],
                eligible_doc_ids=[],
                tau_dense=cfg.tau_dense,
                tau_bm25=cfg.tau_bm25,
                top_raw_cosine=0.0,
                top_raw_bm25=0.0,
                top_raw_doc_id=None,
            )

        # 1. Governance filtering FIRST
        eligible_docs = filter_documents_for_query(
            self.governed_documents,
            clean_query,
            as_of=as_of,
            include_review=include_review,
        )
        eligible_doc_ids = sorted({d.doc_id for d in eligible_docs})
        eligible_indices = [
            idx for idx, chunk in enumerate(self.chunks) if chunk.doc_id in eligible_doc_ids
        ]
        if not eligible_indices:
            return RetrievalOutcome(
                query=query,
                passed_gate=False,
                results=[],
                eligible_doc_ids=[],
                tau_dense=cfg.tau_dense,
                tau_bm25=cfg.tau_bm25,
                top_raw_cosine=0.0,
                top_raw_bm25=0.0,
                top_raw_doc_id=None,
            )

        sub_chunks = [self.chunks[idx] for idx in eligible_indices]
        sub_vectors = self.vectors[eligible_indices]

        # 2. Dense cosine similarity
        q_vec = embed_client.embed_texts([clean_query])[0]
        cosine_scores = (sub_vectors @ q_vec).astype(np.float64).tolist()

        # 3. Lexical LuceneBM25 over eligible chunks
        query_tokens = tokenize_for_bm25(clean_query)
        bm25_engine = LuceneBM25([c.tokens for c in sub_chunks])
        bm25_scores = (
            bm25_engine.get_scores(query_tokens).astype(np.float64).tolist()
            if query_tokens
            else [0.0] * len(sub_chunks)
        )

        # 4. Reciprocal Rank Fusion (RRF) for ordering ONLY
        dense_order = sorted(range(len(sub_chunks)), key=lambda i: cosine_scores[i], reverse=True)
        dense_ranks = {idx: rank for rank, idx in enumerate(dense_order, start=1)}

        bm25_positive = [i for i in range(len(sub_chunks)) if bm25_scores[i] > 0.0]
        bm25_order = sorted(bm25_positive, key=lambda i: bm25_scores[i], reverse=True)
        bm25_ranks = {idx: rank for rank, idx in enumerate(bm25_order, start=1)}

        query_codes = extract_exact_codes(clean_query)

        rrf_scores: list[float] = []
        for i in range(len(sub_chunks)):
            score = 1.0 / (rrf_k + dense_ranks[i])
            if i in bm25_ranks:
                score += 1.0 / (rrf_k + bm25_ranks[i])
            rrf_scores.append(score)

        ranked_indices = sorted(
            range(len(sub_chunks)),
            key=lambda i: (rrf_scores[i], cosine_scores[i], bm25_scores[i]),
            reverse=True,
        )

        top_raw_idx = ranked_indices[0]
        top_raw_cosine = round(float(cosine_scores[top_raw_idx]), 4)
        top_raw_bm25 = round(float(bm25_scores[top_raw_idx]), 4)
        top_raw_doc_id = sub_chunks[top_raw_idx].doc_id

        # 5. Absolute Relevance Gate (rejects top-1 RRF hits that lack real absolute relevance)
        accepted: list[RetrievedChunk] = []
        for i in ranked_indices:
            chunk = sub_chunks[i]
            cos_val = float(cosine_scores[i])
            bm25_val = float(bm25_scores[i])
            matched_codes = sorted(query_codes & set(chunk.tokens))
            has_exact_code = len(matched_codes) > 0

            passes_dense = cos_val >= cfg.tau_dense
            passes_lexical_code = bm25_val >= cfg.tau_bm25 and has_exact_code

            if passes_dense or passes_lexical_code:
                accepted.append(
                    RetrievedChunk(
                        chunk=chunk,
                        cosine_score=round(cos_val, 4),
                        bm25_score=round(bm25_val, 4),
                        rrf_score=round(rrf_scores[i], 6),
                        has_exact_code_match=has_exact_code,
                        matched_codes=matched_codes,
                    )
                )
                if len(accepted) >= top_k:
                    break

        return RetrievalOutcome(
            query=query,
            passed_gate=len(accepted) > 0,
            results=accepted,
            eligible_doc_ids=eligible_doc_ids,
            tau_dense=cfg.tau_dense,
            tau_bm25=cfg.tau_bm25,
            top_raw_cosine=top_raw_cosine,
            top_raw_bm25=top_raw_bm25,
            top_raw_doc_id=top_raw_doc_id,
        )


def calibrate_on_question_bank(
    *,
    index: PersistentHybridIndex,
    embed_client: EmbeddingClient,
    questions_yaml_path: Path | None = None,
    output_report_path: Path | None = None,
    as_of: date | None = None,
) -> dict[str, Any]:
    """Calibrate `(tau_dense, tau_bm25)` strictly on the `calibration` set in `eval/questions.yaml`.

    Never reads or touches `held_out` items during calibration.
    """
    q_path = questions_yaml_path or (get_project_root() / "eval" / "questions.yaml")
    raw_bank = yaml.safe_load(q_path.read_text(encoding="utf-8"))
    calibration_items: list[dict[str, Any]] = raw_bank["calibration"]

    # Probe with permissive gate (tau_dense=-1.0) to inspect true raw score distributions
    probe_thresholds = ThresholdConfig(tau_dense=-1.0, tau_bm25=999.0)
    positive_cosines: list[float] = []
    negative_cosines: list[float] = []
    item_diagnostics: list[dict[str, Any]] = []

    for item in calibration_items:
        outcome = index.search(
            item["question"],
            embed_client=embed_client,
            top_k=4,
            as_of=as_of,
            thresholds=probe_thresholds,
        )
        best_cos = max((r.cosine_score for r in outcome.results), default=0.0)
        best_bm25 = max((r.bm25_score for r in outcome.results), default=0.0)
        is_trap = item["expected_behavior"] == "tidak_tahu"
        if is_trap:
            negative_cosines.append(best_cos)
        else:
            positive_cosines.append(best_cos)

        item_diagnostics.append(
            {
                "id": item["id"],
                "category": item["category"],
                "expected_behavior": item["expected_behavior"],
                "expected_sources": item["expected_sources"],
                "max_cosine": round(best_cos, 4),
                "max_bm25": round(best_bm25, 4),
                "top_doc_ids": [r.chunk.doc_id for r in outcome.results[:3]],
            }
        )

    if not positive_cosines or not negative_cosines:
        raise ValueError("Calibration set must contain both positive and out-of-doc trap items.")

    min_pos_cos = min(positive_cosines)
    max_neg_cos = max(negative_cosines)
    if min_pos_cos <= max_neg_cos:
        raise RuntimeError(
            f"Calibration separation failed: min_positive_cosine ({min_pos_cos:.4f}) "
            f"<= max_negative_cosine ({max_neg_cos:.4f})."
        )

    selected_tau_dense = round((min_pos_cos + max_neg_cos) / 2.0, 4)
    selected_tau_bm25 = DEFAULT_TAU_BM25
    selected = ThresholdConfig(tau_dense=selected_tau_dense, tau_bm25=selected_tau_bm25)

    # Re-verify every calibration item under the selected thresholds
    verified_passes = 0
    for idx_item, item in enumerate(calibration_items):
        verdict = index.search(
            item["question"],
            embed_client=embed_client,
            top_k=4,
            as_of=as_of,
            thresholds=selected,
        )
        retrieved_docs = {r.chunk.doc_id for r in verdict.results}
        if item["expected_behavior"] == "tidak_tahu":
            ok = not verdict.passed_gate and len(verdict.results) == 0
        else:
            ok = verdict.passed_gate and set(item["expected_sources"]).issubset(retrieved_docs)
        item_diagnostics[idx_item]["calibration_pass"] = ok
        if ok:
            verified_passes += 1

    report: dict[str, Any] = {
        "calibrated_at": datetime.now(UTC).isoformat(),
        "question_bank": str(q_path.relative_to(get_project_root()).as_posix())
        if q_path.is_relative_to(get_project_root())
        else str(q_path),
        "calibration_set_size": len(calibration_items),
        "held_out_touched": False,
        "score_distribution": {
            "min_positive_cosine": round(min_pos_cos, 4),
            "max_negative_cosine": round(max_neg_cos, 4),
            "separation_margin": round(min_pos_cos - max_neg_cos, 4),
        },
        "selected_thresholds": {
            "tau_dense": selected_tau_dense,
            "tau_bm25": selected_tau_bm25,
            "rrf_k": DEFAULT_RRF_K,
        },
        "calibration_accuracy": {
            "passed": verified_passes,
            "total": len(calibration_items),
        },
        "items": item_diagnostics,
    }

    if output_report_path is not None:
        _atomic_write_bytes(
            output_report_path,
            (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode("utf-8"),
        )

    return report
