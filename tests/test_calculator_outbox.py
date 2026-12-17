"""Layer 2 deterministic unit tests for F09 (calculator.py + outbox.py)."""

from __future__ import annotations

import json
import random
from decimal import Decimal
from pathlib import Path

import httpx

from src.assistant.calculator import calculate_indicators, write_indicator_report
from src.assistant.outbox import (
    OutboxStore,
    compute_idempotency_key,
    sync_outbox,
)
from src.common.config import get_project_root


def test_calculator_exact_decimal_truth_table_and_report(tmp_path: Path) -> None:
    root = get_project_root()
    report = calculate_indicators(
        csv_path=root / "data" / "indikator.csv",
        rules_path=root / "config" / "indicator_rules.yaml",
    )
    assert report.periode == "2026"
    assert report.revisi == 1
    assert report.cap_100 is False

    by_code = report.by_code()
    assert set(by_code.keys()) == {"I1", "I2", "I3", "I4", "I5"}

    # I1: 164000/200000 = 82.0%, D02 target = 85 (NOT D01 80) -> 82/85*100 = 96.47
    i1 = by_code["I1"]
    assert i1.target_berlaku == Decimal("85")
    assert i1.nilai_dasar == Decimal("82")
    assert i1.capaian_rounded == Decimal("96.47")
    assert i1.status == "terhitung"
    assert i1.to_api_payload() == {
        "kode": "I1",
        "status": "terhitung",
        "capaian": 96.47,
        "sumber": ["indikator.csv", "D02_pedoman_2026.md", "D03_definisi.md"],
    }

    # I2: 58/150*100 = 38.666666... / 30 * 100 = 128.8888... -> 128.89 (uncapped, no premature rounding!)
    i2 = by_code["I2"]
    assert i2.capaian_rounded == Decimal("128.89")
    assert i2.status == "terhitung"
    assert i2.to_api_payload()["capaian"] == 128.89

    # I3: 260/200000*1000 = 1.3 per_1000, rumus_disahkan=false -> capaian None, nilai_dasar=1.3 kept
    i3 = by_code["I3"]
    assert i3.nilai_dasar == Decimal("1.3")
    assert i3.capaian_exact is None
    assert i3.status == "rumus belum disahkan"
    assert i3.to_api_payload() == {
        "kode": "I3",
        "status": "rumus belum disahkan",
        "capaian": None,
        "sumber": ["indikator.csv", "D03_definisi.md"],
    }

    # I4: empty numerator -> "belum ada data" (never 0)
    i4 = by_code["I4"]
    assert i4.nilai_dasar is None
    assert i4.capaian_exact is None
    assert i4.status == "belum ada data"

    # I5: zero denominator -> "tidak valid"
    i5 = by_code["I5"]
    assert i5.nilai_dasar is None
    assert i5.capaian_exact is None
    assert i5.status == "tidak valid"

    # Verify atomic report JSON preserves I3 nilai_dasar=1.3
    out_report = write_indicator_report(report, tmp_path / "hasil_indikator.json")
    data = json.loads(out_report.read_text(encoding="utf-8"))
    i3_rec = next(row for row in data["indikator"] if row["kode"] == "I3")
    assert i3_rec["nilai_dasar"] == 1.3
    assert i3_rec["capaian"] is None
    assert i3_rec["status"] == "rumus belum disahkan"


def test_outbox_scripted_503_retries_identical_idempotency_key(tmp_path: Path) -> None:
    store = OutboxStore(tmp_path / "outbox.sqlite")
    payload = {
        "kode": "I1",
        "status": "terhitung",
        "capaian": 96.47,
        "sumber": ["indikator.csv", "D02_pedoman_2026.md", "D03_definisi.md"],
    }
    row = store.enqueue_item(periode="2026", revisi=1, kode="I1", payload=payload)
    expected_key = compute_idempotency_key("2026", "I1", 1)
    assert row.idempotency_key == expected_key
    assert row.status == "pending"

    scripted_statuses = [503, 503, 201]
    seen_keys: list[str] = []
    stored_remote: dict[str, dict] = {}
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET" and request.url.path == "/":
            return httpx.Response(200, json=list(stored_remote.values()))
        if request.method == "POST" and request.url.path == "/hasil":
            key = request.headers.get("Idempotency-Key", "")
            seen_keys.append(key)
            status = scripted_statuses.pop(0)
            if status == 201:
                body = json.loads(request.content.decode("utf-8"))
                stored_remote[key] = body
                return httpx.Response(201, json=body)
            return httpx.Response(status, json={"galat": "sibuk, coba lagi"})
        return httpx.Response(404)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        summary = sync_outbox(
            store,
            api_base_url="http://mock.local",
            max_attempts=5,
            http_client=client,
            sleep_fn=sleeps.append,
            rng=random.Random(42),
        )

    assert seen_keys == [expected_key, expected_key, expected_key]
    assert len(sleeps) == 2
    assert summary.sent_count == 1
    assert summary.pending_count == 0
    assert summary.failed_count == 0
    assert summary.remote_count == 1
    updated = store.get_row(expected_key)
    assert updated is not None
    assert updated.attempts == 3
    assert updated.last_http_status == 201


def test_outbox_fail_fast_on_422_and_pending_after_exhaustion_resume(tmp_path: Path) -> None:
    store = OutboxStore(tmp_path / "outbox.sqlite")
    bad_row = store.enqueue_item(
        periode="2026", revisi=1, kode="I1", payload={"kode": "I1"}
    )
    transient_row = store.enqueue_item(
        periode="2026",
        revisi=1,
        kode="I2",
        payload={"kode": "I2", "status": "terhitung", "capaian": 128.89, "sumber": ["indikator.csv"]},
    )

    calls_by_code: dict[str, list[str]] = {"I1": [], "I2": []}
    phase = {"allow_i2": False}
    remote_store: dict[str, dict] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=list(remote_store.values()))
        body = json.loads(request.content.decode("utf-8"))
        kode = body["kode"]
        key = request.headers["Idempotency-Key"]
        calls_by_code[kode].append(key)
        if kode == "I1":
            return httpx.Response(422, json={"galat": "body tidak lengkap"})
        if not phase["allow_i2"]:
            return httpx.Response(503, json={"galat": "sibuk"})
        remote_store[key] = body
        return httpx.Response(201, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        first = sync_outbox(
            store,
            api_base_url="http://mock.local",
            max_attempts=3,
            http_client=client,
            sleep_fn=lambda _: None,
            rng=random.Random(7),
        )
        # I1 failed fast on 422 (1 attempt only); I2 exhausted 3 attempts and STAYED pending
        assert calls_by_code["I1"] == [bad_row.idempotency_key]
        assert calls_by_code["I2"] == [transient_row.idempotency_key] * 3
        assert first.failed_count == 1
        assert first.pending_count == 1
        assert first.sent_count == 0
        assert store.get_row(bad_row.idempotency_key).status == "failed"
        assert store.get_row(transient_row.idempotency_key).status == "pending"

        # Now server recovers -> resume sends ONLY pending I2 with the exact same Idempotency-Key
        phase["allow_i2"] = True
        resumed = sync_outbox(
            store,
            api_base_url="http://mock.local",
            max_attempts=3,
            http_client=client,
            sleep_fn=lambda _: None,
            rng=random.Random(7),
        )
        assert len(calls_by_code["I1"]) == 1  # failed row NOT retried
        assert calls_by_code["I2"] == [transient_row.idempotency_key] * 4
        assert resumed.sent_count == 1
        assert resumed.pending_count == 0
        assert resumed.failed_count == 1
        assert resumed.remote_codes == ["I2"]


def test_outbox_reconciliation_restores_missing_rows_after_remote_restart(tmp_path: Path) -> None:
    root = get_project_root()
    report = calculate_indicators(
        csv_path=root / "data" / "indikator.csv",
        rules_path=root / "config" / "indicator_rules.yaml",
    )
    store = OutboxStore(tmp_path / "outbox.sqlite")
    enqueued = store.enqueue_report(report)
    original_keys = {r.kode: r.idempotency_key for r in enqueued}

    remote_mem: dict[str, dict] = {}
    keys_sent: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "GET":
            return httpx.Response(200, json=list(remote_mem.values()))
        key = request.headers["Idempotency-Key"]
        body = json.loads(request.content.decode("utf-8"))
        keys_sent.append((body["kode"], key))
        if key in remote_mem:
            return httpx.Response(200, json=remote_mem[key])
        remote_mem[key] = body
        return httpx.Response(201, json=body)

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        s1 = sync_outbox(store, api_base_url="http://mock.local", http_client=client)
        assert s1.sent_count == 5
        assert s1.remote_count == 5

        # Simulate api_tiruan.py restart wiping in-memory SIMPAN
        remote_mem.clear()

        s2 = sync_outbox(
            store, api_base_url="http://mock.local", http_client=client, reconcile=True
        )
        assert sorted(s2.requeued_from_reconciliation) == ["I1", "I2", "I3", "I4", "I5"]
        assert s2.sent_count == 5
        assert s2.remote_count == 5
        assert s2.remote_codes == ["I1", "I2", "I3", "I4", "I5"]

    # Every resend used the exact same persisted Idempotency-Key
    for kode, key in keys_sent:
        assert key == original_keys[kode]
