from __future__ import annotations

import argparse
import os
import shutil
import signal
import ssl
import subprocess
import sys
import threading
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TextIO

_insecure_ssl_ctx = ssl.create_default_context()
_insecure_ssl_ctx.check_hostname = False
_insecure_ssl_ctx.verify_mode = ssl.CERT_NONE

sys.dont_write_bytecode = True

from scripts.kill_services import kill_services


ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "var" / "lib" / "elderly-care"
LOG_DIR = ROOT / "var" / "log" / "launcher"

PYTHON_PORT = 8000
FRONTEND_PORT = 8080
JAVA_PORT = 8081

PYTHON_HEALTH = f"http://127.0.0.1:{PYTHON_PORT}/health"
FRONTEND_HEALTH = f"http://127.0.0.1:{FRONTEND_PORT}/proxy/runtime-status"
JAVA_HEALTH = f"http://127.0.0.1:{JAVA_PORT}/actuator/health"


@dataclass
class ServiceSpec:
    name: str
    cwd: Path
    command: list[str]
    env: dict[str, str]
    health_url: str
    health_timeout_s: int
    log_path: Path


@dataclass
class StartedService:
    spec: ServiceSpec
    process: subprocess.Popen[str]
    log_handle: TextIO
    log_thread: threading.Thread


def _urlopen(url, timeout=2):
    ctx = _insecure_ssl_ctx if url.startswith("https://") else None
    return urllib.request.urlopen(url, timeout=timeout, context=ctx)


def _http_ok(url: str) -> bool:
    try:
        with _urlopen(url) as resp:
            return 200 <= resp.status < 300
    except Exception:
        return False


def _wait_http_ok(url: str, timeout_s: int, process: subprocess.Popen[str] | None = None, log_path: Path | None = None) -> None:
    deadline = time.time() + timeout_s
    last_err: Exception | None = None
    while time.time() < deadline:
        if process is not None and process.poll() is not None:
            raise RuntimeError(
                f"process exited before health check passed: {url}\n{_tail_log(log_path)}"
            )
        try:
            with _urlopen(url, timeout=3) as resp:
                if 200 <= resp.status < 300:
                    return
        except Exception as exc:
            last_err = exc
        time.sleep(1)
    raise RuntimeError(f"health check timeout: {url} ({last_err})\n{_tail_log(log_path)}")


def _tail_log(path: Path | None, lines: int = 40) -> str:
    if path is None or not path.exists():
        return ""
    try:
        content = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ""
    tail = "\n".join(content[-lines:])
    return f"recent log tail from {path}:\n{tail}" if tail else ""


def _find_java_home(env: dict[str, str]) -> str | None:
    candidates = [
        env.get("JAVA_HOME"),
        str(Path(sys.prefix) / "lib" / "jvm"),
        str(Path(env.get("CONDA_PREFIX", "")) / "lib" / "jvm") if env.get("CONDA_PREFIX") else None,
        "/home/yulongtea/miniconda3/envs/ZTC/lib/jvm",
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return None


def _build_base_env() -> dict[str, str]:
    env = os.environ.copy()
    env["DATA_DIR"] = str(DATA_DIR)
    env.setdefault("PYTHONUNBUFFERED", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    env.setdefault("PYTHONDONTWRITEBYTECODE", "1")
    env.setdefault("MALLOC_ARENA_MAX", "2")
    env.setdefault("OMP_NUM_THREADS", "1")
    env.setdefault("OPENBLAS_NUM_THREADS", "1")
    conda_prefix = env.get("CONDA_PREFIX", "").strip()
    if conda_prefix:
        extra_libs = [
            str(Path(conda_prefix) / "lib" / "python3.10" / "site-packages" / "nvidia" / "cudnn" / "lib"),
            str(Path(conda_prefix) / "lib" / "python3.10" / "site-packages" / "nvidia" / "cublas" / "lib"),
            str(Path(conda_prefix) / "lib" / "python3.10" / "site-packages" / "nvidia" / "cuda_nvrtc" / "lib"),
        ]
        existing = [path for path in extra_libs if Path(path).exists()]
        if existing:
            current = [item for item in env.get("LD_LIBRARY_PATH", "").split(":") if item]
            env["LD_LIBRARY_PATH"] = ":".join(existing + [item for item in current if item not in existing])
    java_home = _find_java_home(env)
    if java_home:
        env["JAVA_HOME"] = java_home
        env["PATH"] = f"{java_home}/bin:{env.get('PATH', '')}"
    return env


def _ensure_dependencies(mode: str, env: dict[str, str]) -> None:
    required = ["mvn"]
    if mode == "docker":
        required = ["docker"]
    else:
        required = ["mvn", "java"]
    for binary in required:
        if shutil.which(binary, path=env.get("PATH")) is None:
            raise RuntimeError(f"missing required executable: {binary}")


def _build_java_jar(env: dict[str, str]) -> Path:
    java_dir = ROOT / "algorithm" / "java"
    print("[build] packaging java service jar...")
    subprocess.check_call(
        ["mvn", "-q", "-DskipTests", "package"],
        cwd=str(java_dir),
        env=env,
    )
    target_dir = java_dir / "target"
    candidates = sorted(
        path for path in target_dir.glob("*.jar")
        if not path.name.endswith(".original")
    )
    if not candidates:
        raise RuntimeError(f"java package succeeded but no runnable jar found in {target_dir}")
    return candidates[-1]


def _service_specs(java_jar: Path) -> list[ServiceSpec]:
    env = _build_base_env()
    uvicorn_bin = shutil.which("uvicorn", path=env.get("PATH"))
    if not uvicorn_bin:
        raise RuntimeError("missing required executable: uvicorn")

    python_env = env.copy()
    python_env.update(
        {
            "PYTHONPATH": str(ROOT / "algorithm" / "python"),
            "MODELS_YAML": str(ROOT / "configs" / "models.yaml"),
            "JAVA_BASE_URL": f"http://127.0.0.1:{JAVA_PORT}",
            "FALL_ONNX_PROVIDERS": env.get("FALL_ONNX_PROVIDERS", "CPUExecutionProvider"),
            "BGE_ONNX_PROVIDERS": env.get("BGE_ONNX_PROVIDERS", "CUDAExecutionProvider,CPUExecutionProvider"),
            "BGE_ONNX_BATCH_SIZE": env.get("BGE_ONNX_BATCH_SIZE", "1"),
            "RAG_QUERY_VECTOR_LOCAL": env.get("RAG_QUERY_VECTOR_LOCAL", "0"),
            "SENSEVOICE_DEVICE_ID": env.get("SENSEVOICE_DEVICE_ID", "0"),
            "SENSEVOICE_THREADS": env.get("SENSEVOICE_THREADS", "2"),
            "SHERPA_TTS_THREADS": env.get("SHERPA_TTS_THREADS", "4"),
            "SHERPA_TTS_PROVIDER": env.get("SHERPA_TTS_PROVIDER", "cuda"),
            "SHERPA_TTS_SUBPROCESS": env.get("SHERPA_TTS_SUBPROCESS", "0"),
            "RUNTIME_ASR_WORKERS": env.get("RUNTIME_ASR_WORKERS", "1"),
            "RUNTIME_USE_MOCK_AUDIO": env.get("RUNTIME_USE_MOCK_AUDIO", "0"),
            "RUNTIME_SESSION_WINDOW_SECONDS": env.get("RUNTIME_SESSION_WINDOW_SECONDS", "15"),
        }
    )

    java_env = env.copy()
    java_env.update(
        {
            "MODEL_SERVICE_BASE_URL": f"http://127.0.0.1:{PYTHON_PORT}",
            "DEBUG": "false",
            "LOGGING_LEVEL_ROOT": "INFO",
        }
    )

    frontend_env = env.copy()
    frontend_env.update(
        {
            "JAVA_SERVICE_BASE": f"http://127.0.0.1:{JAVA_PORT}",
            "MODEL_SERVICE_BASE": f"http://127.0.0.1:{PYTHON_PORT}",
            "FRONTEND_PROXY_PORT": str(FRONTEND_PORT),
        }
    )

    return [
        ServiceSpec(
            name="python-service",
            cwd=ROOT,
            command=[
                uvicorn_bin,
                "app.main:app",
                "--app-dir",
                str(ROOT / "algorithm" / "python"),
                "--host",
                "0.0.0.0",
                "--port",
                str(PYTHON_PORT),
            ],
            env=python_env,
            health_url=PYTHON_HEALTH,
            health_timeout_s=120,
            log_path=LOG_DIR / "python-service.log",
        ),
        ServiceSpec(
            name="java-service",
            cwd=ROOT / "algorithm" / "java",
            command=[
                "java",
                "-Xms64m",
                "-Xmx96m",
                "-XX:+UseSerialGC",
                "-jar",
                str(java_jar),
                f"--server.port={JAVA_PORT}",
            ],
            env=java_env,
            health_url=JAVA_HEALTH,
            health_timeout_s=180,
            log_path=LOG_DIR / "java-service.log",
        ),
        ServiceSpec(
            name="frontend-proxy",
            cwd=ROOT,
            command=[sys.executable, str(ROOT / "frontend_proxy_server.py")],
            env=frontend_env,
            health_url=FRONTEND_HEALTH,
            health_timeout_s=60,
            log_path=LOG_DIR / "frontend-proxy.log",
        ),
    ]


def _start_service(spec: ServiceSpec) -> StartedService | None:
    if _http_ok(spec.health_url):
        print(f"[reuse] {spec.name} already healthy: {spec.health_url}")
        return None

    LOG_DIR.mkdir(parents=True, exist_ok=True)
    spec.log_path.parent.mkdir(parents=True, exist_ok=True)
    log_handle = spec.log_path.open("a", encoding="utf-8")
    print(f"[start] {spec.name}: {' '.join(spec.command)}")
    process = subprocess.Popen(
        spec.command,
        cwd=str(spec.cwd),
        env=spec.env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
        start_new_session=True,
    )
    log_thread = threading.Thread(
        target=_tee_process_output,
        args=(spec.name, process.stdout, log_handle),
        name=f"{spec.name}-log-tee",
        daemon=True,
    )
    log_thread.start()
    _wait_http_ok(spec.health_url, spec.health_timeout_s, process=process, log_path=spec.log_path)
    print(f"[ready] {spec.name}: {spec.health_url}")
    print(f"[logs] {spec.name}: {spec.log_path}")
    return StartedService(spec=spec, process=process, log_handle=log_handle, log_thread=log_thread)


def _tee_process_output(service_name: str, stdout: IO[str] | None, log_handle: TextIO) -> None:
    if stdout is None:
        return
    try:
        for line in stdout:
            log_handle.write(line)
            log_handle.flush()
            if _should_echo_line(service_name, line):
                print(f"[{service_name}] {line}", end="")
    finally:
        try:
            stdout.close()
        except Exception:
            pass


def _should_echo_line(service_name: str, line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return False
    if service_name == "java-service" and " DEBUG " in line:
        return False
    noisy_markers = [
        "ALSA lib ",
        "jack server is not running",
        "Cannot connect to server socket",
        "Cannot connect to server request channel",
        "JackShmReadWritePtr",
        "global cap_v4l.cpp",
        "global cap.cpp",
    ]
    return not any(marker in line for marker in noisy_markers)


def _stop_service(service: StartedService) -> None:
    proc = service.process
    if proc.poll() is None:
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait(timeout=5)
    service.log_thread.join(timeout=2)
    service.log_handle.close()


def _run_local() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    env = _build_base_env()
    _ensure_dependencies("local", env)
    print("[cleanup] clearing old local services before startup...")
    cleanup_rc = kill_services(protected_pids={os.getpid()})
    if cleanup_rc != 0:
        raise RuntimeError(
            "pre-start cleanup did not finish cleanly. "
            "Please check the reported leftover processes above; "
            "if any are stuck in D state, a reboot is usually required."
        )

    started: list[StartedService] = []
    try:
        java_jar = _build_java_jar(env)
        for spec in _service_specs(java_jar):
            started_service = _start_service(spec)
            if started_service is not None:
                started.append(started_service)

        print("")
        print("Services are up:")
        print(f"- Frontend: http://127.0.0.1:{FRONTEND_PORT}")
        print(f"- Python:   http://127.0.0.1:{PYTHON_PORT}")
        print(f"- Java:     http://127.0.0.1:{JAVA_PORT}")
        print(f"- Logs:     {LOG_DIR}")
        print("")
        print("Press Ctrl+C to stop services started by this launcher.")

        while True:
            time.sleep(1)
            for service in started:
                if service.process.poll() is not None:
                    raise RuntimeError(
                        f"{service.spec.name} exited unexpectedly.\n{_tail_log(service.spec.log_path)}"
                    )
    except KeyboardInterrupt:
        print("\nStopping services...")
    finally:
        for service in reversed(started):
            _stop_service(service)


def _run_docker() -> None:
    env = _build_base_env()
    _ensure_dependencies("docker", env)
    subprocess.check_call(["docker", "compose", "up", "--build", "-d"], cwd=str(ROOT), env=env)
    _wait_http_ok(PYTHON_HEALTH, timeout_s=120)
    _wait_http_ok(JAVA_HEALTH, timeout_s=180)
    _wait_http_ok(FRONTEND_HEALTH, timeout_s=120)
    print(f"frontend-proxy: {FRONTEND_HEALTH}")
    print(f"model-service:  {PYTHON_HEALTH}")
    print(f"agent-service:  {JAVA_HEALTH}")


def run(mode: str = "local") -> None:
    if mode == "docker":
        _run_docker()
    else:
        _run_local()


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Unified launcher for zte_project services.")
    parser.add_argument(
        "--docker",
        action="store_true",
        help="Use docker compose instead of the local ZTC-based launcher.",
    )
    return parser.parse_args()


if __name__ == "__main__":
    args = _parse_args()
    run(mode="docker" if args.docker else "local")
