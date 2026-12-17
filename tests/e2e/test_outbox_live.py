"""Layer 3 E2E test for F09: real untouched `data/api_tiruan.py` convergence & restart recovery."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

import httpx

import manage
from src.assistant.calculator import calculate_indicators
from src.assistant.outbox import DEFAULT_API_TIRUAN_URL, OutboxStore, sync_outbox
from src.common.config import get_project_root, load_app_settings


def _spawn_api_tiruan(root: Path) -> subprocess.Popen[bytes]:
    proc = subprocess.Popen(
        [sys.executable, str(root / "data" / "api_tiruan.py")],
        cwd=str(root),
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + 10.0
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(f"api_tiruan.py exited prematurely with code {proc.returncode}")
        try:
            with httpx.Client(timeout=1.5, trust_env=False) as client:
                r = client.get(f"{DEFAULT_API_TIRUAN_URL}/")
            if r.status_code == 200:
                return proc
        except httpx.HTTPError:
            pass
        time.sleep(0.15)
    proc.terminate()
    raise RuntimeError("Timed out waiting for data/api_tiruan.py on :8099")


def _stop_proc(proc: subprocess.Popen[bytes] | None) -> None:
    if proc is None:
        return
    if proc.poll() is None:
        manage.terminate_pid_tree(proc.pid)
    manage.wait_for_port_free("127.0.0.1", 8099, timeout_sec=5.0)


def test_real_api_tiruan_three_syncs_and_restart_reconciliation(tmp_path: Path) -> None:
    root = get_project_root()
    settings = load_app_settings()
    manage.stop_all_services(root=root, settings=settings)

    report = calculate_indicators(
        csv_path=root / "data" / "indikator.csv",
        rules_path=root / "config" / "indicator_rules.yaml",
    )
    store = OutboxStore(tmp_path / "e2e_outbox.sqlite")
    store.enqueue_report(report)

    proc: subprocess.Popen[bytes] | None = None
    try:
        proc = _spawn_api_tiruan(root)

        # 1. Run sync THREE times against the real flaky (30% 503) api_tiruan.py
        for _ in range(3):
            summary = sync_outbox(
                store,
                api_base_url=DEFAULT_API_TIRUAN_URL,
                max_attempts=10,
                base_backoff_sec=0.05,
                max_backoff_sec=0.3,
            )
            assert summary.pending_count == 0
            assert summary.failed_count == 0
            assert summary.sent_count == 5

        with httpx.Client(timeout=5.0, trust_env=False) as client:
            remote_after_3 = client.get(f"{DEFAULT_API_TIRUAN_URL}/").json()

        assert len(remote_after_3) == 5
        codes_after_3 = sorted(item["kode"] for item in remote_after_3)
        assert codes_after_3 == ["I1", "I2", "I3", "I4", "I5"]
        by_code = {item["kode"]: item for item in remote_after_3}
        assert by_code["I1"]["capaian"] == 96.47
        assert by_code["I2"]["capaian"] == 128.89
        assert by_code["I3"]["capaian"] is None
        assert by_code["I3"]["status"] == "rumus belum disahkan"
        assert by_code["I4"]["capaian"] is None
        assert by_code["I4"]["status"] == "belum ada data"
        assert by_code["I5"]["capaian"] is None
        assert by_code["I5"]["status"] == "tidak valid"

        # 2. Restart api_tiruan.py (in-memory SIMPAN is wiped!)
        _stop_proc(proc)
        proc = _spawn_api_tiruan(root)

        with httpx.Client(timeout=5.0, trust_env=False) as client:
            assert client.get(f"{DEFAULT_API_TIRUAN_URL}/").json() == []

        # 3. Sync again -> GET / reconciliation detects missing rows and restores all 5 cleanly
        restored = sync_outbox(
            store,
            api_base_url=DEFAULT_API_TIRUAN_URL,
            max_attempts=10,
            base_backoff_sec=0.05,
            max_backoff_sec=0.3,
            reconcile=True,
        )
        assert sorted(restored.requeued_from_reconciliation) == ["I1", "I2", "I3", "I4", "I5"]
        assert restored.sent_count == 5
        assert restored.pending_count == 0
        assert restored.remote_count == 5
        assert restored.remote_codes == ["I1", "I2", "I3", "I4", "I5"]

        # 4. Verify demo-check scenario registration in manage.py
        manage.register_default_health_scenarios(settings, root)
        scenarios = dict(manage.get_registered_demo_scenarios())
        assert "outbox_idempotent_sync" in scenarios
    finally:
        _stop_proc(proc)
