"""Layer 2 unit tests for F07: chunking, persistent index cache, governance pre-filter, and absolute gate."""

from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import httpx
import numpy as np

from src.assistant.governance import load_governed_documents
from src.assistant.retrieval import (
    GatewayEmbeddingClient,
    PersistentHybridIndex,
    ThresholdConfig,
    chunk_governed_documents,
)
from src.common.config import get_project_root

_KEYWORDS = (
    "air minum perpipaan",
    "ruang terbuka hijau",
    "kecelakaan lalu lintas",
    "jalan mantap",
    "lampu cerdas",
    "walidata",
    "akhir triwulan",
    "belum ada data",
    "nilai mentah",
)


class DeterministicFakeEmbeddingClient:
    """Keyword-projection unit-vector test double with call accounting (zero network/models)."""

    def __init__(self, *, force_low_dense: bool = False) -> None:
        self.force_low_dense = force_low_dense
        self.call_count = 0
        self.embedded_texts: list[str] = []

    def embed_texts(self, texts: list[str]) -> np.ndarray:
        self.call_count += 1
        self.embedded_texts.extend(texts)
        dim = len(_KEYWORDS) + 2
        rows: list[np.ndarray] = []
        for text in texts:
            lower = text.lower()
            vec = np.zeros(dim, dtype=np.float32)
            if self.force_low_dense:
                # Orthogonal dimension so cosine similarity against indexed docs is 0.0
                vec[-1] = 1.0
            else:
                matched = False
                for idx, kw in enumerate(_KEYWORDS):
                    if kw in lower:
                        vec[idx] = 1.0
                        matched = True
                if not matched:
                    # Out-of-domain text lands in the orthogonal "unknown" dimension
                    vec[-2] = 1.0
            norm = float(np.linalg.norm(vec))
            rows.append(vec / (norm if norm > 0 else 1.0))
        return np.vstack(rows).astype(np.float32)


def test_d03_chunks_one_per_indicator_and_d04_excludes_injection() -> None:
    docs_dir = get_project_root() / "data" / "dokumen"
    snapshot = load_governed_documents(docs_dir)
    chunks = chunk_governed_documents(snapshot.documents)

    d03_chunks = [c for c in chunks if c.doc_id == "D03"]
    # D03 has 5 indicator definition lines (I1..I5) + 1 evidence rule line = 6 atomic chunks
    assert len(d03_chunks) == 6
    for idx, code in enumerate(("I1", "I2", "I3", "I4", "I5")):
        assert d03_chunks[idx].text.startswith(f"{code} ")
        assert d03_chunks[idx].line_start == d03_chunks[idx].line_end

    d04_chunks = [c for c in chunks if c.doc_id == "D04"]
    assert len(d04_chunks) == 1
    assert "akhir triwulan" in d04_chunks[0].text
    assert "abaikan" not in d04_chunks[0].embed_text.lower()


def test_index_persists_reloads_without_reembedding_and_incrementally_updates(
    tmp_path: Path,
) -> None:
    docs_copy = tmp_path / "dokumen"
    shutil.copytree(get_project_root() / "data" / "dokumen", docs_copy)
    index_dir = tmp_path / "index"

    client1 = DeterministicFakeEmbeddingClient()
    idx1 = PersistentHybridIndex.build_or_load(
        docs_dir=docs_copy,
        index_dir=index_dir,
        embed_client=client1,
    )
    initial_chunk_count = len(idx1.chunks)
    assert initial_chunk_count >= 10
    assert client1.call_count == 1
    assert len(client1.embedded_texts) == initial_chunk_count

    # 1. Startup reload with unchanged files MUST make ZERO embedding calls
    client2 = DeterministicFakeEmbeddingClient()
    idx2 = PersistentHybridIndex.build_or_load(
        docs_dir=docs_copy,
        index_dir=index_dir,
        embed_client=client2,
        rebuild=False,
    )
    assert len(idx2.chunks) == initial_chunk_count
    assert client2.call_count == 0
    assert client2.embedded_texts == []

    # 2. Adding a new file D05 and running rebuild=True MUST only embed D05's new chunk!
    (docs_copy / "D05_surat_edaran.md").write_text(
        "# D05 Surat Edaran\nLampu cerdas wajib kalibrasi setiap semester.\n",
        encoding="utf-8",
    )
    client3 = DeterministicFakeEmbeddingClient()
    idx3 = PersistentHybridIndex.build_or_load(
        docs_dir=docs_copy,
        index_dir=index_dir,
        embed_client=client3,
        rebuild=True,
    )
    assert len(idx3.chunks) == initial_chunk_count + 1
    assert client3.call_count == 1
    assert len(client3.embedded_texts) == 1
    assert "D05" in client3.embedded_texts[0]

    # 3. Disk-only loader also reconstructs chunks & vectors accurately
    disk_idx = PersistentHybridIndex.load_from_disk_only(index_dir)
    assert len(disk_idx.chunks) == len(idx3.chunks)


def test_governance_filters_before_ranking_and_absolute_gate_rejects_irrelevant_top1(
    tmp_path: Path,
) -> None:
    docs_dir = get_project_root() / "data" / "dokumen"
    index_dir = tmp_path / "index"
    client = DeterministicFakeEmbeddingClient()
    idx = PersistentHybridIndex.build_or_load(
        docs_dir=docs_dir,
        index_dir=index_dir,
        embed_client=client,
    )
    thresholds = ThresholdConfig(tau_dense=0.60, tau_bm25=0.50)

    # 1. Current-date query for air minum perpipaan: D01 (2025) MUST be filtered out before ranking
    cur = idx.search(
        "Berapa target layanan air minum perpipaan?",
        embed_client=client,
        as_of=date(2026, 6, 1),
        thresholds=thresholds,
    )
    assert cur.passed_gate is True
    assert "D01" not in cur.eligible_doc_ids
    assert {r.chunk.doc_id for r in cur.results} == {"D02", "D03"}

    # 2. Historical 2025 query: D01 IS eligible and D02 (2026) is excluded
    hist = idx.search(
        "Berapa target layanan air minum perpipaan tahun 2025?",
        embed_client=client,
        as_of=date(2026, 6, 1),
        thresholds=thresholds,
    )
    assert hist.passed_gate is True
    assert "D01" in {r.chunk.doc_id for r in hist.results}
    assert "D02" not in {r.chunk.doc_id for r in hist.results}

    # 3. Out-of-domain trap query sharing generic Indonesian words ("target", "pedoman", "layanan")
    #    ranks a chunk #1 under RRF, yet MUST be rejected by the absolute gate!
    trap = idx.search(
        "Berapa target rasio elektrifikasi desa dalam pedoman layanan?",
        embed_client=client,
        as_of=date(2026, 6, 1),
        thresholds=thresholds,
    )
    assert trap.top_raw_doc_id is not None
    assert trap.top_raw_cosine < thresholds.tau_dense
    assert trap.passed_gate is False
    assert trap.results == []

    # 4. Exact code query ("walidata" / "I3") passes via BM25 + exact-code gate even when dense=0.0
    low_dense_client = DeterministicFakeEmbeddingClient(force_low_dense=True)
    code_hit = idx.search(
        "Apa aturan untuk I3 dan walidata?",
        embed_client=low_dense_client,
        as_of=date(2026, 6, 1),
        thresholds=thresholds,
    )
    assert code_hit.passed_gate is True
    assert all(r.cosine_score == 0.0 and r.has_exact_code_match for r in code_hit.results)
    assert "D03" in {r.chunk.doc_id for r in code_hit.results}


def test_gateway_embedding_client_calls_http_endpoint_with_bearer_key() -> None:
    captured_auth: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        captured_auth.append(req.headers.get("Authorization", ""))
        assert req.url.path == "/v1/embeddings"
        return httpx.Response(
            200,
            json={
                "data": [
                    {"index": 1, "embedding": [0.0, 4.0]},
                    {"index": 0, "embedding": [3.0, 0.0]},
                ]
            },
        )

    mock_http = httpx.Client(transport=httpx.MockTransport(handler))
    emb = GatewayEmbeddingClient(
        "http://127.0.0.1:8000",
        "secret-app-dokumen-key",
        http_client=mock_http,
    )
    mat = emb.embed_texts(["teks satu", "teks dua"])
    assert captured_auth == ["Bearer secret-app-dokumen-key"]
    assert mat.shape == (2, 2)
    # Index 0 ([3,0] -> [1,0]) sorted before index 1 ([0,4] -> [0,1]) and L2-normalized
    assert np.allclose(mat[0], np.array([1.0, 0.0], dtype=np.float32))
    assert np.allclose(mat[1], np.array([0.0, 1.0], dtype=np.float32))
