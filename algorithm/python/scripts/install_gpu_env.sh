#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
PY_DIR="${ROOT_DIR}/algorithm/python"

cd "${PY_DIR}"

if [[ ! -d ".venv" ]]; then
  python3 -m venv .venv
fi

.venv/bin/pip install --upgrade pip

# GPU-capable dependency installation (no pip cache to reduce disk pressure).
.venv/bin/pip install --no-cache-dir -r requirements.txt

echo "Dependency installation completed."
echo "ONNX Runtime provider check:"
.venv/bin/python - <<'PY'
try:
    import onnxruntime as ort
    print("onnxruntime_version:", ort.__version__)
    print("available_providers:", ort.get_available_providers())
except Exception as exc:
    print("onnxruntime_check_failed:", exc)
PY
