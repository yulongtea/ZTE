from __future__ import annotations

import os
import site
import sys
from pathlib import Path
from typing import List


_BOOTSTRAP_MARKER = "ZTE_PROJECT_RUNTIME_BOOTSTRAPPED"
_REEXEC_MARKER = "ZTE_PROJECT_RUNTIME_REEXECED"


def _candidate_library_dirs() -> List[str]:
    python_version = f"python{sys.version_info.major}.{sys.version_info.minor}"
    candidates: List[Path] = []

    site_roots = [Path(sys.prefix)]
    for site_path in site.getsitepackages():
        site_roots.append(Path(site_path).parent.parent)

    seen_roots = set()
    deduped_roots: List[Path] = []
    for root in site_roots:
        root_str = str(root)
        if root_str in seen_roots:
            continue
        seen_roots.add(root_str)
        deduped_roots.append(root)

    for root in deduped_roots:
        nvidia_root = root / "lib" / python_version / "site-packages" / "nvidia"
        if nvidia_root.is_dir():
            candidates.extend(
                [
                    nvidia_root / "cudnn" / "lib",
                    nvidia_root / "cublas" / "lib",
                    nvidia_root / "cuda_nvrtc" / "lib",
                    nvidia_root / "cuda_runtime" / "lib",
                    nvidia_root / "cusolver" / "lib",
                    nvidia_root / "cusparse" / "lib",
                    nvidia_root / "curand" / "lib",
                ]
            )

    candidates.extend(
        [
            Path("/usr/lib/wsl/lib"),
            Path("/usr/local/cuda/lib64"),
            Path("/usr/local/cuda/targets/x86_64-linux/lib"),
        ]
    )

    result: List[str] = []
    seen = set()
    for path in candidates:
        path_str = str(path)
        if path_str in seen or not path.is_dir():
            continue
        seen.add(path_str)
        result.append(path_str)
    return result


def bootstrap_runtime() -> None:
    if os.environ.get(_BOOTSTRAP_MARKER) == "1":
        return

    existing = [value for value in os.environ.get("LD_LIBRARY_PATH", "").split(":") if value]
    existing_set = set(existing)
    additions = [path for path in _candidate_library_dirs() if path not in existing_set]

    if additions:
        os.environ["LD_LIBRARY_PATH"] = ":".join(additions + existing)

    os.environ[_BOOTSTRAP_MARKER] = "1"

    # LD_LIBRARY_PATH only affects future exec() / subprocess boundaries.
    if additions and os.environ.get(_REEXEC_MARKER) != "1":
        os.environ[_REEXEC_MARKER] = "1"
        os.execv(sys.executable, [sys.executable] + sys.argv)


def get_ort_providers(ort_module) -> List[str]:
    available = set(ort_module.get_available_providers())
    configured = os.getenv("ORT_PROVIDERS", "").strip()
    if configured:
        requested = [item.strip() for item in configured.split(",") if item.strip()]
        providers = [provider for provider in requested if provider in available]
        if providers:
            if "CPUExecutionProvider" not in providers:
                providers.append("CPUExecutionProvider")
            return providers

    providers: List[str] = []

    # Skip TensorRT here to avoid forcing libnvinfer runtime dependency.
    if "CUDAExecutionProvider" in available:
        providers.append("CUDAExecutionProvider")

    providers.append("CPUExecutionProvider")
    return providers
