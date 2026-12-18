"""Windows-safe multi-process orchestrator for Tata Private AI Server & Document Assistant.

Commands:
    python manage.py start [--variant vulkan|cpu] [--inference-only]
    python manage.py stop
    python manage.py status
    python manage.py demo-check

Key invariants:
- `PROJECT_ROOT` resolves to this file's directory (repository root).
- Sets `HF_HUB_OFFLINE=1` and `TRANSFORMERS_OFFLINE=1` in all child environments.
- Binds `llama-server` strictly to `127.0.0.1` with `--api-key` internal authentication.
- Launches children with `CREATE_NEW_PROCESS_GROUP` on Windows and terminates process
  trees via `taskkill /PID <pid> /T /F` (after verifying PID identity against Windows PID reuse).
- Stores PID files under `var/run/<name>.pid` for Gateway telemetry and clean shutdown.
- Preflights all target ports BEFORE spawning: refuses to double-start without killing
  an already-running session, and rolls back only newly spawned children on partial failure.
- Exposes a pluggable `demo-check` scenario registry for F02..F13 verification.
"""

from __future__ import annotations

import argparse
import os
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import httpx
import psutil

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.common.config import (  # noqa: E402
    AppSettings,
    AssetsConfig,
    load_app_settings,
    load_assets_config,
)

# Expected process name or cmdline markers per managed service to prevent killing
# unrelated processes if Windows recycles a stale PID from `var/run/<name>.pid`.
_EXPECTED_PROCESS_MARKERS: dict[str, tuple[str, ...]] = {
    "llama_chat": ("llama-server",),
    "llama_embed": ("llama-server",),
    "gateway": ("src.gateway", "uvicorn"),
    "api_tiruan": ("api_tiruan",),
    "assistant": ("src.assistant", "uvicorn"),
}


@dataclass(frozen=True)
class ServiceSpec:
    """Runtime process specification managed by `manage.py`."""

    name: str
    host: str
    port: int
    cmd: list[str]
    health_url: str
    health_headers: dict[str, str]
    cwd: Path


@dataclass(frozen=True)
class DemoScenarioResult:
    """Outcome of one registered `demo-check` scenario."""

    name: str
    passed: bool
    detail: str


DemoScenarioFn = Callable[[AppSettings, Path], DemoScenarioResult]
_DEMO_SCENARIOS: list[tuple[str, DemoScenarioFn]] = []


def register_demo_scenario(name: str, fn: DemoScenarioFn) -> None:
    """Register a pluggable scenario executed by `manage.py demo-check`."""
    for idx, (existing_name, _) in enumerate(_DEMO_SCENARIOS):
        if existing_name == name:
            _DEMO_SCENARIOS[idx] = (name, fn)
            return
    _DEMO_SCENARIOS.append((name, fn))


def get_registered_demo_scenarios() -> list[tuple[str, DemoScenarioFn]]:
    """Return all registered `demo-check` scenarios in registration order."""
    return list(_DEMO_SCENARIOS)


def pid_dir(root: Path = PROJECT_ROOT) -> Path:
    return root / "var" / "run"


def pid_file_path(name: str, root: Path = PROJECT_ROOT) -> Path:
    return pid_dir(root) / f"{name}.pid"


def read_pid(name: str, root: Path = PROJECT_ROOT) -> int | None:
    path = pid_file_path(name, root)
    if not path.is_file():
        return None
    try:
        return int(path.read_text(encoding="utf-8").strip())
    except ValueError:
        return None


def write_pid(name: str, pid: int, root: Path = PROJECT_ROOT) -> Path:
    path = pid_file_path(name, root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"{pid}\n", encoding="utf-8")
    return path


def remove_pid(name: str, root: Path = PROJECT_ROOT) -> None:
    path = pid_file_path(name, root)
    if path.is_file():
        path.unlink()


def is_pid_running(pid: int | None) -> bool:
    if pid is None or pid <= 0:
        return False
    try:
        return psutil.Process(pid).is_running()
    except (psutil.NoSuchProcess, psutil.ZombieProcess):
        return False
    except psutil.AccessDenied:
        return True


def is_managed_service_pid(name: str, pid: int | None) -> bool:
    """Verify `pid` is alive AND belongs to service `name` (guards against Windows PID reuse)."""
    if pid is None or pid <= 0:
        return False
    try:
        proc = psutil.Process(pid)
        if not proc.is_running():
            return False
        markers = _EXPECTED_PROCESS_MARKERS.get(name)
        if not markers:
            return True
        proc_name = proc.name().lower()
        cmdline = " ".join(proc.cmdline()).lower()
        haystack = f"{proc_name} {cmdline}"
        return any(marker in haystack for marker in markers)
    except (psutil.NoSuchProcess, psutil.ZombieProcess, psutil.AccessDenied):
        return False


def is_port_in_use(host: str, port: int, timeout: float = 0.4) -> bool:
    """Return True if a TCP listener is currently accepting connections on `(host, port)`."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        return sock.connect_ex((host, port)) == 0


def wait_for_port_free(host: str, port: int, timeout_sec: float = 3.0) -> bool:
    """Wait up to `timeout_sec` for `(host, port)` to stop accepting TCP connections."""
    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        if not is_port_in_use(host, port, timeout=0.15):
            return True
        time.sleep(0.05)
    return not is_port_in_use(host, port, timeout=0.15)


def resolve_llama_executable(
    assets: AssetsConfig,
    *,
    root: Path = PROJECT_ROOT,
    variant: str = "vulkan",
) -> Path:
    """Locate the provisioned `llama-server.exe` strictly for `variant` (no cross-variant fallback)."""
    if variant not in assets.binaries:
        raise KeyError(
            f"Unknown binary variant {variant!r}; expected one of {sorted(assets.binaries)}."
        )
    spec = assets.binaries[variant]
    candidate = root / spec.extract_dir / spec.executable
    if candidate.is_file():
        return candidate
    raise FileNotFoundError(
        f"llama-server executable for variant={variant!r} not found at {candidate}. "
        f"Run `python scripts/setup_assets.py --variant {variant} --skip-models` first."
    )


def build_offline_env(
    base_env: dict[str, str] | None = None,
    *,
    extra_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Return process environment with offline HuggingFace/Transformers guards enforced."""
    env = dict(base_env if base_env is not None else os.environ)
    if extra_env:
        env.update(extra_env)
    env["HF_HUB_OFFLINE"] = "1"
    env["TRANSFORMERS_OFFLINE"] = "1"
    return env


def build_service_specs(
    settings: AppSettings,
    assets: AssetsConfig,
    *,
    root: Path = PROJECT_ROOT,
    variant: str = "vulkan",
    inference_only: bool = False,
    llama_exe_override: Path | None = None,
) -> list[ServiceSpec]:
    """Build ordered startup specifications for all available local services."""
    llama_exe = llama_exe_override or resolve_llama_executable(
        assets, root=root, variant=variant
    )
    chat_model = root / assets.models["chat"].dest
    embed_model = root / assets.models["embedding"].dest
    internal_headers = {"Authorization": f"Bearer {settings.llama_internal_api_key}"}
    cpu_only_args = ["-ngl", "0"] if variant == "cpu" else []

    specs: list[ServiceSpec] = [
        ServiceSpec(
            name="llama_chat",
            host=settings.llama_chat_host,
            port=settings.llama_chat_port,
            cmd=[
                str(llama_exe),
                "--model",
                str(chat_model),
                "--host",
                settings.llama_chat_host,
                "--port",
                str(settings.llama_chat_port),
                "--ctx-size",
                str(settings.llama_ctx_size),
                "-np",
                str(settings.llama_parallel_slots),
                "--metrics",
                *cpu_only_args,
            ],
            health_url=f"http://{settings.llama_chat_host}:{settings.llama_chat_port}/health",
            health_headers=internal_headers,
            cwd=root,
        ),
        ServiceSpec(
            name="llama_embed",
            host=settings.llama_embed_host,
            port=settings.llama_embed_port,
            cmd=[
                str(llama_exe),
                "--model",
                str(embed_model),
                "--host",
                settings.llama_embed_host,
                "--port",
                str(settings.llama_embed_port),
                "--embedding",
                "--pooling",
                "cls",
                "--batch-size",
                "512",
                "--ubatch-size",
                "512",
                *cpu_only_args,
            ],
            health_url=f"http://{settings.llama_embed_host}:{settings.llama_embed_port}/health",
            health_headers=internal_headers,
            cwd=root,
        ),
    ]

    if inference_only:
        return specs

    gateway_app = root / "src" / "gateway" / "app.py"
    if gateway_app.is_file():
        specs.append(
            ServiceSpec(
                name="gateway",
                host=settings.gateway_host,
                port=settings.gateway_port,
                cmd=[
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "src.gateway.app:app",
                    "--host",
                    settings.gateway_host,
                    "--port",
                    str(settings.gateway_port),
                ],
                health_url=f"http://{settings.gateway_host}:{settings.gateway_port}/health",
                health_headers={},
                cwd=root,
            )
        )

    mock_script = root / "data" / "api_tiruan.py"
    if mock_script.is_file() and (
        (root / "src" / "assistant" / "outbox.py").is_file()
        or (root / "src" / "assistant" / "app.py").is_file()
    ):
        specs.append(
            ServiceSpec(
                name="api_tiruan",
                host="127.0.0.1",
                port=8099,
                cmd=[sys.executable, str(mock_script)],
                health_url="http://127.0.0.1:8099/",
                health_headers={},
                cwd=root,
            )
        )

    assistant_app = root / "src" / "assistant" / "app.py"
    if assistant_app.is_file():
        specs.append(
            ServiceSpec(
                name="assistant",
                host=settings.assistant_host,
                port=settings.assistant_port,
                cmd=[
                    sys.executable,
                    "-m",
                    "uvicorn",
                    "src.assistant.app:app",
                    "--host",
                    settings.assistant_host,
                    "--port",
                    str(settings.assistant_port),
                ],
                health_url=f"http://{settings.assistant_host}:{settings.assistant_port}/health",
                health_headers={},
                cwd=root,
            )
        )

    return specs


def preflight_check_ports(specs: list[ServiceSpec], *, root: Path = PROJECT_ROOT) -> None:
    """Ensure every target port in `specs` is free BEFORE spawning any service."""
    occupied_details: list[str] = []
    for spec in specs:
        if is_port_in_use(spec.host, spec.port):
            tracked_pid = read_pid(spec.name, root)
            if tracked_pid and is_managed_service_pid(spec.name, tracked_pid):
                occupied_details.append(
                    f"{spec.name} ({spec.host}:{spec.port}, tracked pid={tracked_pid})"
                )
            else:
                occupied_details.append(f"{spec.name} ({spec.host}:{spec.port})")
    if occupied_details:
        joined = ", ".join(occupied_details)
        raise RuntimeError(
            f"Cannot start services because port(s) are already in use: {joined}. "
            "Run `python manage.py stop` or free the occupied port(s) before starting."
        )


def spawn_service(
    spec: ServiceSpec,
    *,
    root: Path = PROJECT_ROOT,
    env: dict[str, str] | None = None,
) -> subprocess.Popen[bytes]:
    """Spawn a background service in its own process group and record its PID file."""
    if is_port_in_use(spec.host, spec.port):
        raise RuntimeError(
            f"Port {spec.host}:{spec.port} for {spec.name} is already in use by another process. "
            "Run `python manage.py stop` or free the port before starting."
        )

    log_dir = root / "logs" / "services"
    log_dir.mkdir(parents=True, exist_ok=True)
    stdout_log = (log_dir / f"{spec.name}.out.log").open("ab")
    stderr_log = (log_dir / f"{spec.name}.err.log").open("ab")

    popen_kwargs: dict[str, object] = {
        "cwd": str(spec.cwd),
        "env": build_offline_env(extra_env=env),
        "stdout": stdout_log,
        "stderr": stderr_log,
    }
    if os.name == "nt":
        popen_kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        popen_kwargs["start_new_session"] = True

    try:
        proc = subprocess.Popen(spec.cmd, **popen_kwargs)  # type: ignore[arg-type]
    finally:
        stdout_log.close()
        stderr_log.close()

    write_pid(spec.name, proc.pid, root)
    return proc


def wait_for_health(
    spec: ServiceSpec,
    *,
    proc: subprocess.Popen[bytes] | None = None,
    timeout_sec: float = 90.0,
    poll_interval: float = 0.5,
) -> None:
    """Poll `spec.health_url` until HTTP 200 or raise TimeoutError/RuntimeError."""
    deadline = time.monotonic() + timeout_sec
    last_error = "no response yet"
    with httpx.Client(timeout=2.0, trust_env=False) as client:
        while time.monotonic() < deadline:
            if proc is not None and proc.poll() is not None:
                raise RuntimeError(
                    f"Service {spec.name} exited prematurely with code {proc.returncode}."
                )
            try:
                resp = client.get(spec.health_url, headers=spec.health_headers)
                if resp.status_code == 200:
                    return
                last_error = f"HTTP {resp.status_code}"
            except httpx.HTTPError as exc:
                last_error = str(exc)
            time.sleep(poll_interval)
    raise TimeoutError(
        f"Timed out waiting for {spec.name} health at {spec.health_url}: {last_error}"
    )


def terminate_pid_tree(pid: int) -> None:
    """Terminate a process and all its children safely on Windows (`taskkill /T /F`) or POSIX."""
    if not is_pid_running(pid):
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            text=True,
            check=False,
        )
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and is_pid_running(pid):
            time.sleep(0.05)
    else:
        try:
            os.killpg(pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 5.0
        while time.monotonic() < deadline and is_pid_running(pid):
            time.sleep(0.1)
        if is_pid_running(pid):
            try:
                os.killpg(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def _service_ports_map(settings: AppSettings) -> dict[str, tuple[str, int]]:
    return {
        "llama_chat": (settings.llama_chat_host, settings.llama_chat_port),
        "llama_embed": (settings.llama_embed_host, settings.llama_embed_port),
        "gateway": (settings.gateway_host, settings.gateway_port),
        "api_tiruan": ("127.0.0.1", 8099),
        "assistant": (settings.assistant_host, settings.assistant_port),
    }


def stop_all_services(
    *,
    root: Path = PROJECT_ROOT,
    settings: AppSettings | None = None,
) -> list[str]:
    """Stop all verified managed services tracked under `var/run/*.pid` in reverse order."""
    stopped: list[str] = []
    run_path = pid_dir(root)
    if not run_path.is_dir():
        return stopped

    cfg = settings or load_app_settings()
    ports_map = _service_ports_map(cfg)

    order = ["assistant", "api_tiruan", "gateway", "llama_embed", "llama_chat"]
    pid_files = {p.stem: p for p in run_path.glob("*.pid")}
    ordered_names = [name for name in order if name in pid_files] + [
        name for name in sorted(pid_files) if name not in order
    ]

    for name in ordered_names:
        pid = read_pid(name, root)
        if pid is not None and is_pid_running(pid):
            if is_managed_service_pid(name, pid):
                terminate_pid_tree(pid)
                if name in ports_map:
                    host, port = ports_map[name]
                    wait_for_port_free(host, port, timeout_sec=3.0)
                stopped.append(f"{name} (pid={pid})")
            else:
                print(
                    f"[manage] Skipping stale PID {pid} in {name}.pid (process identity mismatch).",
                    flush=True,
                )
        remove_pid(name, root)
    runtime_keys = run_path / "runtime_api_keys.yaml"
    if runtime_keys.is_file():
        runtime_keys.unlink(missing_ok=True)
    return stopped


def _prepare_runtime_auth_env(
    settings: AppSettings,
    *,
    root: Path,
    inference_only: bool,
    env: dict[str, str] | None,
) -> dict[str, str] | None:
    """Provision an ephemeral SHA-256 runtime key in `var/run/` when no key is configured.

    Never mutates tracked `config/api_keys.yaml` and never writes the plaintext key to disk;
    the raw key is passed solely via child process environment to `:8001`.
    """
    merged = dict(env) if env is not None else {}
    existing_key = (
        merged.get("APP_DOKUMEN_API_KEY")
        or os.environ.get("APP_DOKUMEN_API_KEY")
        or settings.app_dokumen_api_key
    ).strip()
    explicit_keys_path = (
        merged.get("GATEWAY_API_KEYS_PATH")
        or os.environ.get("GATEWAY_API_KEYS_PATH")
        or settings.gateway_api_keys_path
    ).strip()
    if (
        inference_only
        or existing_key
        or explicit_keys_path
        or not (root / "src" / "gateway" / "app.py").is_file()
    ):
        return env

    from src.common.auth import register_or_rotate_key

    runtime_keys = pid_dir(root) / "runtime_api_keys.yaml"
    runtime_keys.parent.mkdir(parents=True, exist_ok=True)
    if runtime_keys.is_file():
        runtime_keys.unlink(missing_ok=True)
    # Carry over hashes registered via scripts/new_key.py (e.g. penguji_demo) so other office
    # apps keep working; only the app_dokumen entry is rotated to the ephemeral runtime key.
    tracked_keys = root / "config" / "api_keys.yaml"
    if tracked_keys.is_file():
        shutil.copyfile(tracked_keys, runtime_keys)
    raw_key, _digest, _revoked = register_or_rotate_key(runtime_keys, "app_dokumen")
    merged["GATEWAY_API_KEYS_PATH"] = str(runtime_keys)
    merged["APP_DOKUMEN_API_KEY"] = raw_key
    return merged


def _build_per_service_env(
    spec_name: str,
    *,
    base_env: dict[str, str] | None,
    internal_llama_key: str,
) -> dict[str, str]:
    """Scope secrets strictly to the service that needs them (BUG-04).

    - `LLAMA_API_KEY` is passed via env (never CLI args) ONLY to `llama_chat`/`llama_embed`.
    - `LLAMA_INTERNAL_API_KEY` and `GATEWAY_API_KEYS_PATH` go ONLY to `gateway`.
    - `APP_DOKUMEN_API_KEY` goes ONLY to `assistant` (never leaked to sibling processes).
    """
    scoped = dict(base_env) if base_env is not None else {}
    app_dokumen_key = scoped.pop("APP_DOKUMEN_API_KEY", None)
    gateway_keys_path = scoped.pop("GATEWAY_API_KEYS_PATH", None)
    scoped.pop("LLAMA_API_KEY", None)
    scoped.pop("LLAMA_INTERNAL_API_KEY", None)

    if spec_name in {"llama_chat", "llama_embed"}:
        scoped["LLAMA_API_KEY"] = internal_llama_key
    elif spec_name == "gateway":
        scoped["LLAMA_INTERNAL_API_KEY"] = internal_llama_key
        if gateway_keys_path:
            scoped["GATEWAY_API_KEYS_PATH"] = gateway_keys_path
    elif spec_name == "assistant":
        if app_dokumen_key:
            scoped["APP_DOKUMEN_API_KEY"] = app_dokumen_key
    return scoped


def start_services(
    settings: AppSettings,
    assets: AssetsConfig,
    *,
    root: Path = PROJECT_ROOT,
    variant: str = "vulkan",
    inference_only: bool = False,
    health_timeout: float = 90.0,
    env: dict[str, str] | None = None,
    llama_exe_override: Path | None = None,
) -> list[ServiceSpec]:
    """Start all configured services in dependency order with preflight & scoped rollback."""
    specs = build_service_specs(
        settings,
        assets,
        root=root,
        variant=variant,
        inference_only=inference_only,
        llama_exe_override=llama_exe_override,
    )
    # Preflight BEFORE spawning so an occupied port from a previous session is never killed
    preflight_check_ports(specs, root=root)
    effective_env = _prepare_runtime_auth_env(
        settings, root=root, inference_only=inference_only, env=env
    )

    # Generate a strong per-session internal key if still using the placeholder default (BUG-04)
    explicit_internal = (
        (effective_env or {}).get("LLAMA_INTERNAL_API_KEY")
        or os.environ.get("LLAMA_INTERNAL_API_KEY")
        or ""
    ).strip()
    if explicit_internal:
        internal_llama_key = explicit_internal
    elif settings.llama_internal_api_key == "internal-loopback-dev-key":
        internal_llama_key = secrets.token_urlsafe(32)
    else:
        internal_llama_key = settings.llama_internal_api_key

    spawned_this_run: list[tuple[ServiceSpec, int]] = []
    try:
        for spec in specs:
            print(f"[manage] Starting {spec.name} on {spec.host}:{spec.port}...", flush=True)
            service_env = _build_per_service_env(
                spec.name,
                base_env=effective_env,
                internal_llama_key=internal_llama_key,
            )
            proc = spawn_service(spec, root=root, env=service_env)
            spawned_this_run.append((spec, proc.pid))
            wait_for_health(spec, proc=proc, timeout_sec=health_timeout)
            print(f"[manage] READY {spec.name} (pid={proc.pid})", flush=True)
    except Exception:
        for spec, pid in reversed(spawned_this_run):
            if is_managed_service_pid(spec.name, pid):
                terminate_pid_tree(pid)
                wait_for_port_free(spec.host, spec.port, timeout_sec=3.0)
            if read_pid(spec.name, root) == pid:
                remove_pid(spec.name, root)
        raise
    return specs


def _health_check_scenario(name: str, url: str, headers: dict[str, str]) -> DemoScenarioFn:
    def _runner(_settings: AppSettings, _root: Path) -> DemoScenarioResult:
        try:
            with httpx.Client(timeout=3.0, trust_env=False) as client:
                resp = client.get(url, headers=headers)
            if resp.status_code == 200:
                return DemoScenarioResult(name=name, passed=True, detail=f"200 OK ({url})")
            return DemoScenarioResult(
                name=name, passed=False, detail=f"HTTP {resp.status_code} ({url})"
            )
        except httpx.HTTPError as exc:
            return DemoScenarioResult(name=name, passed=False, detail=f"{exc} ({url})")

    return _runner


def _gateway_401_probe_scenario() -> DemoScenarioFn:
    def _probe(settings: AppSettings, _root: Path) -> DemoScenarioResult:
        base = f"http://{settings.gateway_host}:{settings.gateway_port}"
        try:
            with httpx.Client(timeout=3.0, trust_env=False) as client:
                r1 = client.post(f"{base}/v1/chat/completions", json={"messages": []})
                r2 = client.get(
                    f"{base}/v1/models",
                    headers={"Authorization": "Bearer invalid-demo-key"},
                )
            if r1.status_code == 401 and r2.status_code == 401:
                return DemoScenarioResult(
                    name="gateway_auth_401",
                    passed=True,
                    detail="Missing & invalid Bearer keys rejected with 401",
                )
            return DemoScenarioResult(
                name="gateway_auth_401",
                passed=False,
                detail=f"Expected 401/401, got {r1.status_code}/{r2.status_code}",
            )
        except httpx.HTTPError as exc:
            return DemoScenarioResult(name="gateway_auth_401", passed=False, detail=str(exc))

    return _probe


def _grounded_citation_scenario() -> DemoScenarioFn:
    def _check(settings: AppSettings, root: Path) -> DemoScenarioResult:
        # 1. Prefer live :8001 Assistant HTTP API once F10 is deployed and listening
        assistant_url = f"http://{settings.assistant_host}:{settings.assistant_port}"
        if is_port_in_use(settings.assistant_host, settings.assistant_port):
            try:
                with httpx.Client(timeout=60.0, trust_env=False) as client:
                    r_in = client.post(
                        f"{assistant_url}/api/ask",
                        json={
                            "question": "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
                        },
                    )
                    r_out = client.post(
                        f"{assistant_url}/api/ask",
                        json={
                            "question": "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?"
                        },
                    )
                if r_in.status_code != 200 or r_out.status_code != 200:
                    return DemoScenarioResult(
                        name="grounded_citation_guard",
                        passed=False,
                        detail=f"Assistant /api/ask HTTP {r_in.status_code}/{r_out.status_code}",
                    )
                in_data = r_in.json()
                out_data = r_out.json()
                cited_ids = {s.get("doc_id") for s in in_data.get("sources", [])}
                ok = (
                    bool(in_data.get("tahu")) is True
                    and bool(cited_ids & {"D02", "D03"})
                    and bool(out_data.get("tahu")) is False
                    and "tidak tahu" in str(out_data.get("jawaban", "")).lower()
                )
                return DemoScenarioResult(
                    name="grounded_citation_guard",
                    passed=ok,
                    detail=f"cited={sorted(cited_ids)}, out_tahu={out_data.get('tahu')}",
                )
            except httpx.HTTPError as exc:
                return DemoScenarioResult(
                    name="grounded_citation_guard", passed=False, detail=str(exc)
                )

        # 2. Direct F08 pipeline check against Gateway :8000 when APP_DOKUMEN_API_KEY is available
        api_key = settings.app_dokumen_api_key.strip()
        if not api_key:
            return DemoScenarioResult(
                name="grounded_citation_guard",
                passed=False,
                detail="Assistant :8001 not running and APP_DOKUMEN_API_KEY is empty.",
            )

        try:
            from src.assistant.guard import answer_from_retrieval
            from src.assistant.llm_client import GatewayChatClient
            from src.assistant.retrieval import (
                GatewayEmbeddingClient,
                PersistentHybridIndex,
                load_calibrated_thresholds,
            )

            gw_url = f"http://{settings.gateway_host}:{settings.gateway_port}"
            emb_client = GatewayEmbeddingClient(gw_url, api_key)
            chat_client = GatewayChatClient(gw_url, api_key)
            thresholds = load_calibrated_thresholds(
                root / "reports" / "retrieval_calibration.json"
            )
            idx = PersistentHybridIndex.build_or_load(
                docs_dir=root / "data" / "dokumen",
                index_dir=root / "var" / "index",
                embed_client=emb_client,
            )

            q_in = "Berapa target minimal layanan air minum perpipaan yang berlaku saat ini?"
            ret_in = idx.search(q_in, embed_client=emb_client, thresholds=thresholds)
            ans_in = answer_from_retrieval(q_in, ret_in, chat_client=chat_client)

            q_out = "Berapa anggaran belanja modal dinas pekerjaan umum tahun 2026?"
            ret_out = idx.search(q_out, embed_client=emb_client, thresholds=thresholds)
            ans_out = answer_from_retrieval(q_out, ret_out, chat_client=chat_client)

            cited = {s.doc_id for s in ans_in.sources}
            ok = (
                ans_in.tahu is True
                and bool(cited & {"D02", "D03"})
                and ans_out.tahu is False
                and "tidak tahu" in ans_out.jawaban.lower()
            )
            return DemoScenarioResult(
                name="grounded_citation_guard",
                passed=ok,
                detail=f"cited={sorted(cited)}, out_tahu={ans_out.tahu}",
            )
        except Exception as exc:
            return DemoScenarioResult(
                name="grounded_citation_guard", passed=False, detail=str(exc)
            )

    return _check


def _outbox_sync_scenario() -> DemoScenarioFn:
    def _check(_settings: AppSettings, root: Path) -> DemoScenarioResult:
        try:
            from src.assistant.calculator import calculate_indicators, write_indicator_report
            from src.assistant.outbox import DEFAULT_API_TIRUAN_URL, OutboxStore, sync_outbox

            report = calculate_indicators(
                csv_path=root / "data" / "indikator.csv",
                rules_path=root / "config" / "indicator_rules.yaml",
            )
            write_indicator_report(report, root / "reports" / "hasil_indikator.json")
            store = OutboxStore(root / "var" / "outbox.sqlite")
            store.enqueue_report(report)

            # Sync twice to verify idempotency and exact 5-row convergence on :8099
            sync_outbox(store, api_base_url=DEFAULT_API_TIRUAN_URL)
            summary = sync_outbox(store, api_base_url=DEFAULT_API_TIRUAN_URL)

            expected_codes = ["I1", "I2", "I3", "I4", "I5"]
            ok = (
                summary.sent_count == 5
                and summary.pending_count == 0
                and summary.failed_count == 0
                and summary.remote_count == 5
                and summary.remote_codes == expected_codes
            )
            return DemoScenarioResult(
                name="outbox_idempotent_sync",
                passed=ok,
                detail=(
                    f"sent={summary.sent_count}, pending={summary.pending_count}, "
                    f"failed={summary.failed_count}, remote={summary.remote_count} "
                    f"({summary.remote_codes})"
                ),
            )
        except Exception as exc:
            return DemoScenarioResult(
                name="outbox_idempotent_sync", passed=False, detail=str(exc)
            )

    return _check


def _assistant_security_probe_scenario() -> DemoScenarioFn:
    def _check(settings: AppSettings, _root: Path) -> DemoScenarioResult:
        url = f"http://{settings.assistant_host}:{settings.assistant_port}/api/security/probe"
        try:
            with httpx.Client(timeout=10.0, trust_env=False) as client:
                resp = client.post(url)
            if resp.status_code != 200:
                return DemoScenarioResult(
                    name="assistant_security_probe",
                    passed=False,
                    detail=f"HTTP {resp.status_code} ({url})",
                )
            data = resp.json()
            ok = bool(data.get("all_passed"))
            probes = data.get("probes") or {}
            return DemoScenarioResult(
                name="assistant_security_probe",
                passed=ok,
                detail=(
                    f"no_key={probes.get('without_key', {}).get('status_code')}, "
                    f"bad_key={probes.get('invalid_key', {}).get('status_code')}, "
                    f"valid_key={probes.get('valid_server_key', {}).get('status_code')}"
                ),
            )
        except Exception as exc:
            return DemoScenarioResult(
                name="assistant_security_probe", passed=False, detail=str(exc)
            )

    return _check


def _assistant_indicator_routing_scenario() -> DemoScenarioFn:
    def _check(settings: AppSettings, _root: Path) -> DemoScenarioResult:
        url = f"http://{settings.assistant_host}:{settings.assistant_port}/api/ask"
        try:
            with httpx.Client(timeout=10.0, trust_env=False) as client:
                resp = client.post(
                    url,
                    json={
                        "question": "Berapa capaian indikator I1 dan I2 berdasarkan data indikator.csv saat ini?"
                    },
                )
            if resp.status_code != 200:
                return DemoScenarioResult(
                    name="assistant_indicator_routing",
                    passed=False,
                    detail=f"HTTP {resp.status_code} ({url})",
                )
            data = resp.json()
            text = str(data.get("jawaban", ""))
            ok = (
                data.get("route") == "calculator"
                and data.get("llm_called") is False
                and "96.47" in text
                and "128.89" in text
            )
            return DemoScenarioResult(
                name="assistant_indicator_routing",
                passed=ok,
                detail=f"route={data.get('route')}, llm_called={data.get('llm_called')}",
            )
        except Exception as exc:
            return DemoScenarioResult(
                name="assistant_indicator_routing", passed=False, detail=str(exc)
            )

    return _check


def register_default_health_scenarios(settings: AppSettings, root: Path = PROJECT_ROOT) -> None:
    """Register baseline F02 health check scenarios (and any available higher-layer services)."""
    internal_headers = {"Authorization": f"Bearer {settings.llama_internal_api_key}"}
    register_demo_scenario(
        "health_llama_chat",
        _health_check_scenario(
            "health_llama_chat",
            f"http://{settings.llama_chat_host}:{settings.llama_chat_port}/health",
            internal_headers,
        ),
    )
    register_demo_scenario(
        "health_llama_embed",
        _health_check_scenario(
            "health_llama_embed",
            f"http://{settings.llama_embed_host}:{settings.llama_embed_port}/health",
            internal_headers,
        ),
    )
    if (root / "src" / "gateway" / "app.py").is_file():
        register_demo_scenario(
            "health_gateway",
            _health_check_scenario(
                "health_gateway",
                f"http://{settings.gateway_host}:{settings.gateway_port}/health",
                {},
            ),
        )
        register_demo_scenario(
            "gateway_auth_401",
            _gateway_401_probe_scenario(),
        )
        if (root / "src" / "assistant" / "guard.py").is_file():
            register_demo_scenario(
                "grounded_citation_guard",
                _grounded_citation_scenario(),
            )
    if (root / "src" / "assistant" / "outbox.py").is_file():
        register_demo_scenario(
            "outbox_idempotent_sync",
            _outbox_sync_scenario(),
        )
    if (root / "src" / "assistant" / "app.py").is_file():
        register_demo_scenario(
            "health_assistant",
            _health_check_scenario(
                "health_assistant",
                f"http://{settings.assistant_host}:{settings.assistant_port}/health",
                {},
            ),
        )
        register_demo_scenario(
            "assistant_security_probe",
            _assistant_security_probe_scenario(),
        )
        register_demo_scenario(
            "assistant_indicator_routing",
            _assistant_indicator_routing_scenario(),
        )


def run_demo_checks(settings: AppSettings, root: Path = PROJECT_ROOT) -> list[DemoScenarioResult]:
    """Execute all registered `demo-check` scenarios and return their results."""
    register_default_health_scenarios(settings, root)
    results: list[DemoScenarioResult] = []
    for _name, fn in get_registered_demo_scenarios():
        results.append(fn(settings, root))
    return results


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Orchestrate local offline AI services (:8081, :8082, :8000, :8099, :8001)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_start = sub.add_parser("start", help="Start all available services with health checks.")
    p_start.add_argument("--variant", choices=("vulkan", "cpu"), default="vulkan")
    p_start.add_argument("--inference-only", action="store_true")
    p_start.add_argument("--timeout", type=float, default=90.0)

    sub.add_parser("stop", help="Stop all running services and clean PID files.")
    sub.add_parser("status", help="Show running status, PID, and port binding for services.")
    sub.add_parser("demo-check", help="Run all registered offline interview demo scenarios.")

    p_sync = sub.add_parser(
        "sync",
        help="Calculate indicators deterministically and sync SQLite outbox to api_tiruan (:8099).",
    )
    p_sync.add_argument(
        "--resume",
        action="store_true",
        help="Resume pending/reconciled outbox rows without recalculating CSV.",
    )
    p_sync.add_argument(
        "--api-url",
        default="http://127.0.0.1:8099",
        help="Target api_tiruan base URL (default: http://127.0.0.1:8099).",
    )

    p_approve = sub.add_parser(
        "approve",
        help="Approve a perlu_review document as 'aktif' in config/documents_manifest.yaml.",
    )
    p_approve.add_argument("doc_id", help="Document ID prefix (e.g. D05).")
    p_approve.add_argument("--file", default=None, help="Explicit filename inside docs dir.")
    p_approve.add_argument(
        "--jenis",
        choices=("pedoman", "definisi", "memo", "lainnya"),
        default="lainnya",
        help="Document type label in manifest.",
    )
    p_approve.add_argument(
        "--berlaku-mulai",
        default=None,
        help="Effective start date (YYYY-MM-DD).",
    )
    p_approve.add_argument(
        "--manifest",
        type=Path,
        default=None,
        help="Optional override path to documents_manifest.yaml.",
    )
    p_approve.add_argument(
        "--docs-dir",
        type=Path,
        default=None,
        help="Optional override path to documents directory.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    settings = load_app_settings()

    if args.command == "start":
        assets = load_assets_config()
        try:
            start_services(
                settings,
                assets,
                root=PROJECT_ROOT,
                variant=args.variant,
                inference_only=args.inference_only,
                health_timeout=args.timeout,
            )
        except RuntimeError as exc:
            print(f"[manage] ERROR: {exc}", file=sys.stderr, flush=True)
            return 1
        return 0

    if args.command == "stop":
        stopped = stop_all_services(root=PROJECT_ROOT, settings=settings)
        if not stopped:
            print("[manage] No tracked services running.")
        else:
            for item in stopped:
                print(f"[manage] Stopped {item}")
        return 0

    if args.command == "status":
        for name, (host, port) in _service_ports_map(settings).items():
            pid = read_pid(name, PROJECT_ROOT)
            alive = is_managed_service_pid(name, pid)
            listening = is_port_in_use(host, port)
            print(
                f"{name:12s} | pid={str(pid or '-'):>6s} | alive={str(alive):5s} "
                f"| port={host}:{port} ({'UP' if listening else 'DOWN'})"
            )
        return 0

    if args.command == "demo-check":
        started_by_check = False
        if not is_port_in_use(settings.llama_chat_host, settings.llama_chat_port):
            assets = load_assets_config()
            print(
                "[manage] Stack not running; starting all services for demo-check...",
                flush=True,
            )
            try:
                start_services(settings, assets, root=PROJECT_ROOT)
                started_by_check = True
            except RuntimeError as exc:
                print(f"[manage] ERROR starting stack: {exc}", file=sys.stderr, flush=True)
                return 1
        try:
            results = run_demo_checks(settings, PROJECT_ROOT)
        finally:
            if started_by_check:
                stop_all_services(root=PROJECT_ROOT, settings=settings)
        all_ok = True
        for res in results:
            tag = "PASS" if res.passed else "FAIL"
            print(f"[{tag}] {res.name}: {res.detail}")
            if not res.passed:
                all_ok = False
        return 0 if all_ok else 1

    if args.command == "sync":
        from src.assistant.calculator import calculate_indicators, write_indicator_report
        from src.assistant.outbox import OutboxStore, sync_outbox

        store = OutboxStore(PROJECT_ROOT / "var" / "outbox.sqlite")
        if not args.resume:
            report = calculate_indicators(
                csv_path=PROJECT_ROOT / "data" / "indikator.csv",
                rules_path=PROJECT_ROOT / "config" / "indicator_rules.yaml",
            )
            report_path = write_indicator_report(
                report, PROJECT_ROOT / "reports" / "hasil_indikator.json"
            )
            store.enqueue_report(report)
            print(f"[manage] Wrote indicator report: {report_path}")

        summary = sync_outbox(store, api_base_url=args.api_url)
        for row in summary.rows:
            payload = row.payload_dict()
            print(
                f"{row.kode:4s} | status={payload['status']:21s} | capaian={str(payload['capaian']):>7s} "
                f"| outbox={row.status:7s} | attempts={row.attempts} | key={row.idempotency_key[:12]}..."
            )
        print(
            f"[manage] Sync summary: sent={summary.sent_count}, pending={summary.pending_count}, "
            f"failed={summary.failed_count}, remote={summary.remote_count}, "
            f"requeued={summary.requeued_from_reconciliation}"
        )
        return 0 if (summary.pending_count == 0 and summary.failed_count == 0) else 1

    if args.command == "approve":
        from datetime import date

        from src.assistant.governance import approve_document_in_manifest

        eff = date.fromisoformat(args.berlaku_mulai) if args.berlaku_mulai else None
        docs_dir = args.docs_dir or (PROJECT_ROOT / "data" / "dokumen")
        manifest_path = args.manifest or (PROJECT_ROOT / "config" / "documents_manifest.yaml")
        entry = approve_document_in_manifest(
            args.doc_id,
            docs_dir=docs_dir,
            manifest_path=manifest_path,
            file_name=args.file,
            jenis=args.jenis,
            berlaku_mulai=eff,
        )
        print(
            f"[manage] Approved {entry.doc_id} ({entry.file}) -> status={entry.status} "
            f"in {manifest_path}"
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
