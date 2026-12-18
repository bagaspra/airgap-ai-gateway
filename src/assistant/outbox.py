"""Transactional SQLite Outbox & Idempotent Sync to `api_tiruan.py` (F09, ADR-006).

Guarantees:
- Business `Idempotency-Key = sha256("tata-indikator:{periode}:{kode}:rev{revisi}")`
  is generated and persisted to `var/outbox.sqlite` BEFORE the first HTTP POST.
- Exponential backoff + full jitter on `503` / `5xx` / timeout / connection errors.
- Fail-fast (`status = "failed"`, zero retries) on permanent `4xx` (`400`, `422`).
- Exhausted transient retries keep rows in `status = "pending"` so `sync --resume`
  retries later with the exact same `Idempotency-Key`.
- `GET :8099/` reconciliation detects in-memory server restarts (`SIMPAN` cleared)
  and re-queues locally `sent` rows missing from `:8099` without changing their key.
"""

from __future__ import annotations

import hashlib
import json
import random
import sqlite3
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx

from src.assistant.calculator import IndicatorCalculationReport

DEFAULT_API_TIRUAN_URL = "http://127.0.0.1:8099"
_OUTBOX_LOCKS_GUARD = threading.Lock()
_OUTBOX_SYNC_LOCKS: dict[Path, threading.Lock] = {}


def _get_outbox_sync_lock(db_path: Path) -> threading.Lock:
    resolved = db_path.resolve()
    with _OUTBOX_LOCKS_GUARD:
        lock = _OUTBOX_SYNC_LOCKS.get(resolved)
        if lock is None:
            lock = threading.Lock()
            _OUTBOX_SYNC_LOCKS[resolved] = lock
        return lock


def compute_idempotency_key(periode: str, kode: str, revisi: int) -> str:
    """Compute deterministic business Idempotency-Key per ADR-006."""
    raw = f"tata-indikator:{periode}:{kode}:rev{revisi}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat()


@dataclass(frozen=True)
class OutboxRow:
    """Single persisted record in `outbox_entries`."""

    idempotency_key: str
    periode: str
    revisi: int
    kode: str
    payload_json: str
    status: str  # "pending" | "sent" | "failed"
    attempts: int
    last_http_status: int | None
    last_error: str | None
    created_at: str
    updated_at: str
    sent_at: str | None

    def payload_dict(self) -> dict[str, Any]:
        return dict(json.loads(self.payload_json))

    def to_dict(self) -> dict[str, Any]:
        return {
            "idempotency_key": self.idempotency_key,
            "periode": self.periode,
            "revisi": self.revisi,
            "kode": self.kode,
            "payload": self.payload_dict(),
            "status": self.status,
            "attempts": self.attempts,
            "last_http_status": self.last_http_status,
            "last_error": self.last_error,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "sent_at": self.sent_at,
        }


@dataclass(frozen=True)
class ReconciliationResult:
    """Outcome of reconciling local `sent` rows against `GET :8099/`."""

    reachable: bool
    remote_count: int
    remote_codes: list[str]
    requeued_codes: list[str]
    error: str | None = None


@dataclass(frozen=True)
class SyncSummary:
    """Aggregate result of an outbox synchronization pass."""

    sent_count: int
    pending_count: int
    failed_count: int
    requeued_from_reconciliation: list[str]
    remote_count: int | None
    remote_codes: list[str]
    rows: list[OutboxRow]

    def to_dict(self) -> dict[str, Any]:
        return {
            "sent_count": self.sent_count,
            "pending_count": self.pending_count,
            "failed_count": self.failed_count,
            "requeued_from_reconciliation": list(self.requeued_from_reconciliation),
            "remote_count": self.remote_count,
            "remote_codes": list(self.remote_codes),
            "rows": [r.to_dict() for r in self.rows],
        }


class OutboxStore:
    """SQLite-backed outbox store (`var/outbox.sqlite`)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS outbox_entries (
                    idempotency_key TEXT PRIMARY KEY,
                    periode TEXT NOT NULL,
                    revisi INTEGER NOT NULL,
                    kode TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    status TEXT NOT NULL CHECK (status IN ('pending', 'sent', 'failed')),
                    attempts INTEGER NOT NULL DEFAULT 0,
                    last_http_status INTEGER,
                    last_error TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    sent_at TEXT
                )
                """
            )

    @staticmethod
    def _row_from_record(rec: sqlite3.Row) -> OutboxRow:
        return OutboxRow(
            idempotency_key=str(rec["idempotency_key"]),
            periode=str(rec["periode"]),
            revisi=int(rec["revisi"]),
            kode=str(rec["kode"]),
            payload_json=str(rec["payload_json"]),
            status=str(rec["status"]),
            attempts=int(rec["attempts"]),
            last_http_status=rec["last_http_status"],
            last_error=rec["last_error"],
            created_at=str(rec["created_at"]),
            updated_at=str(rec["updated_at"]),
            sent_at=rec["sent_at"],
        )

    def enqueue_item(
        self,
        *,
        periode: str,
        revisi: int,
        kode: str,
        payload: dict[str, Any],
    ) -> OutboxRow:
        """Persist a single indicator payload with its deterministic Idempotency-Key."""
        key = compute_idempotency_key(periode, kode, revisi)
        payload_json = json.dumps(payload, sort_keys=True, ensure_ascii=False)
        now = _utc_now_iso()

        with self._connect() as conn:
            existing = conn.execute(
                "SELECT * FROM outbox_entries WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
            if existing is None:
                conn.execute(
                    """
                    INSERT INTO outbox_entries (
                        idempotency_key, periode, revisi, kode, payload_json,
                        status, attempts, last_http_status, last_error,
                        created_at, updated_at, sent_at
                    ) VALUES (?, ?, ?, ?, ?, 'pending', 0, NULL, NULL, ?, ?, NULL)
                    """,
                    (key, periode, revisi, kode, payload_json, now, now),
                )
            elif existing["status"] == "pending":
                conn.execute(
                    """
                    UPDATE outbox_entries
                    SET payload_json = ?, updated_at = ?
                    WHERE idempotency_key = ?
                    """,
                    (payload_json, now, key),
                )
            row = conn.execute(
                "SELECT * FROM outbox_entries WHERE idempotency_key = ?",
                (key,),
            ).fetchone()
        return self._row_from_record(row)

    def enqueue_report(self, report: IndicatorCalculationReport) -> list[OutboxRow]:
        """Persist all indicator results from a calculation report before sending."""
        return [
            self.enqueue_item(
                periode=report.periode,
                revisi=report.revisi,
                kode=item.kode,
                payload=item.to_api_payload(),
            )
            for item in report.results
        ]

    def list_rows(self, *, status: str | None = None) -> list[OutboxRow]:
        with self._connect() as conn:
            if status is None:
                records = conn.execute(
                    "SELECT * FROM outbox_entries ORDER BY periode, revisi, kode"
                ).fetchall()
            else:
                records = conn.execute(
                    "SELECT * FROM outbox_entries WHERE status = ? ORDER BY periode, revisi, kode",
                    (status,),
                ).fetchall()
        return [self._row_from_record(r) for r in records]

    def get_row(self, idempotency_key: str) -> OutboxRow | None:
        with self._connect() as conn:
            rec = conn.execute(
                "SELECT * FROM outbox_entries WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        return self._row_from_record(rec) if rec is not None else None

    def record_attempt(
        self,
        idempotency_key: str,
        *,
        status: str,
        http_status: int | None,
        error: str | None,
    ) -> OutboxRow:
        now = _utc_now_iso()
        sent_at = now if status == "sent" else None
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE outbox_entries
                SET status = ?,
                    attempts = attempts + 1,
                    last_http_status = ?,
                    last_error = ?,
                    updated_at = ?,
                    sent_at = COALESCE(?, sent_at)
                WHERE idempotency_key = ?
                """,
                (status, http_status, error, now, sent_at, idempotency_key),
            )
            rec = conn.execute(
                "SELECT * FROM outbox_entries WHERE idempotency_key = ?",
                (idempotency_key,),
            ).fetchone()
        return self._row_from_record(rec)

    def mark_pending_for_reconciliation(self, idempotency_key: str) -> None:
        """Reset a `sent` row back to `pending` when missing on remote `:8099`."""
        now = _utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE outbox_entries
                SET status = 'pending',
                    last_error = 'reconciled: missing from remote server',
                    updated_at = ?
                WHERE idempotency_key = ? AND status = 'sent'
                """,
                (now, idempotency_key),
            )


def _fetch_remote_codes(
    client: httpx.Client,
    api_base_url: str,
) -> tuple[bool, list[dict[str, Any]], str | None]:
    try:
        resp = client.get(f"{api_base_url.rstrip('/')}/")
        if resp.status_code != 200:
            return False, [], f"GET / returned HTTP {resp.status_code}"
        data = resp.json()
        if not isinstance(data, list):
            return False, [], "GET / did not return a JSON list"
        items = [item for item in data if isinstance(item, dict)]
        return True, items, None
    except (httpx.HTTPError, ValueError) as exc:
        return False, [], str(exc)


def reconcile_outbox_with_remote(
    store: OutboxStore,
    client: httpx.Client,
    api_base_url: str,
    *,
    active_periode: str | None = None,
    active_revisi: int | None = None,
) -> ReconciliationResult:
    """Inspect `GET :8099/` and re-queue any locally `sent` rows missing remotely.

    Scoped to `(active_periode, active_revisi)` when provided (or the latest revision per code)
    and compares payload fingerprints `(kode, status, capaian)` so older revisions on `:8099`
    cannot mask missing newer revisions (BUG-08).
    """
    ok, items, err = _fetch_remote_codes(client, api_base_url)
    if not ok:
        return ReconciliationResult(
            reachable=False,
            remote_count=0,
            remote_codes=[],
            requeued_codes=[],
            error=err,
        )

    remote_fingerprints = {
        (str(item.get("kode")), str(item.get("status")), item.get("capaian"))
        for item in items
        if "kode" in item
    }
    remote_codes_set = {str(item["kode"]) for item in items if "kode" in item}
    sent_rows = store.list_rows(status="sent")
    if active_periode is not None and active_revisi is not None:
        target_rows = [
            r for r in sent_rows if r.periode == active_periode and r.revisi == active_revisi
        ]
    else:
        latest_by_code: dict[str, OutboxRow] = {}
        for r in sent_rows:
            prev = latest_by_code.get(r.kode)
            if prev is None or (r.periode, r.revisi) > (prev.periode, prev.revisi):
                latest_by_code[r.kode] = r
        target_rows = list(latest_by_code.values())

    requeued: list[str] = []
    for row in target_rows:
        payload = row.payload_dict()
        fp = (str(payload.get("kode")), str(payload.get("status")), payload.get("capaian"))
        if fp not in remote_fingerprints:
            store.mark_pending_for_reconciliation(row.idempotency_key)
            requeued.append(row.kode)

    return ReconciliationResult(
        reachable=True,
        remote_count=len(items),
        remote_codes=sorted(remote_codes_set),
        requeued_codes=requeued,
    )


def _compute_full_jitter_delay(
    attempt_idx: int,
    *,
    base_backoff_sec: float,
    max_backoff_sec: float,
    rng: random.Random,
) -> float:
    cap = min(max_backoff_sec, base_backoff_sec * (2**attempt_idx))
    return rng.uniform(0.0, cap)


def sync_outbox(
    store: OutboxStore,
    *,
    api_base_url: str = DEFAULT_API_TIRUAN_URL,
    max_attempts: int = 6,
    base_backoff_sec: float = 0.2,
    max_backoff_sec: float = 4.0,
    timeout_sec: float = 5.0,
    reconcile: bool = True,
    active_periode: str | None = None,
    active_revisi: int | None = None,
    http_client: httpx.Client | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    rng: random.Random | None = None,
) -> SyncSummary:
    """Dispatch all pending outbox rows to `POST /hasil` with retry, jitter, lock, and reconciliation."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")

    rand = rng or random.Random()
    base = api_base_url.rstrip("/")
    sync_lock = _get_outbox_sync_lock(store.db_path)

    with sync_lock:
        owns_client = http_client is None
        client = http_client or httpx.Client(timeout=timeout_sec, trust_env=False)

        requeued_codes: list[str] = []
        try:
            if reconcile:
                rec = reconcile_outbox_with_remote(
                    store,
                    client,
                    base,
                    active_periode=active_periode,
                    active_revisi=active_revisi,
                )
                requeued_codes = rec.requeued_codes

            pending_rows = store.list_rows(status="pending")
            for row in pending_rows:
                payload = row.payload_dict()
                headers = {
                    "Idempotency-Key": row.idempotency_key,
                    "Content-Type": "application/json",
                }
                for attempt_idx in range(max_attempts):
                    try:
                        resp = client.post(f"{base}/hasil", headers=headers, json=payload)
                    except (httpx.TimeoutException, httpx.TransportError) as exc:
                        store.record_attempt(
                            row.idempotency_key,
                            status="pending",
                            http_status=None,
                            error=f"{type(exc).__name__}: {exc}",
                        )
                        if attempt_idx + 1 < max_attempts:
                            delay = _compute_full_jitter_delay(
                                attempt_idx,
                                base_backoff_sec=base_backoff_sec,
                                max_backoff_sec=max_backoff_sec,
                                rng=rand,
                            )
                            sleep_fn(delay)
                        continue

                    code = resp.status_code
                    if code in (200, 201):
                        store.record_attempt(
                            row.idempotency_key,
                            status="sent",
                            http_status=code,
                            error=None,
                        )
                        break

                    if 400 <= code < 500:
                        # Permanent client error (400 / 422) -> fail-fast, no retry
                        store.record_attempt(
                            row.idempotency_key,
                            status="failed",
                            http_status=code,
                            error=resp.text[:300],
                        )
                        break

                    # Transient 5xx (e.g. 503 from api_tiruan.py) -> stays pending, retry with jitter
                    store.record_attempt(
                        row.idempotency_key,
                        status="pending",
                        http_status=code,
                        error=resp.text[:300],
                    )
                    if attempt_idx + 1 < max_attempts:
                        delay = _compute_full_jitter_delay(
                            attempt_idx,
                            base_backoff_sec=base_backoff_sec,
                            max_backoff_sec=max_backoff_sec,
                            rng=rand,
                        )
                        sleep_fn(delay)

            ok, final_items, _err = _fetch_remote_codes(client, base)
            remote_count = len(final_items) if ok else None
            remote_codes = (
                sorted({str(item["kode"]) for item in final_items if "kode" in item}) if ok else []
            )
        finally:
            if owns_client:
                client.close()

        all_rows = store.list_rows()
        return SyncSummary(
            sent_count=sum(1 for r in all_rows if r.status == "sent"),
            pending_count=sum(1 for r in all_rows if r.status == "pending"),
            failed_count=sum(1 for r in all_rows if r.status == "failed"),
            requeued_from_reconciliation=requeued_codes,
            remote_count=remote_count,
            remote_codes=remote_codes,
            rows=all_rows,
        )
