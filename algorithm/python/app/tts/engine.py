import base64
import json
import logging
import os
import select
import subprocess
import sys
import threading
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

MODEL_DIR = "models/vits-meto-tts-zh_en"


class SherpaOnnxTTS:
    """Melo/VITS TTS via sherpa_onnx with a persistent subprocess.

    The child process (tts_worker.py) loads the model once on startup, then
    reads JSON requests from stdin and writes JSON responses to stdout.
    """

    def __init__(self, model_dir: str = MODEL_DIR):
        self.model_dir = model_dir
        self.model_path = os.path.join(model_dir, "model.onnx")
        self.lexicon_path = os.path.join(model_dir, "lexicon.txt")
        self.tokens_path = os.path.join(model_dir, "tokens.txt")

        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()
        self._native_sr: Optional[int] = None
        self._response_timeout_s = max(
            2.0,
            float(os.getenv("SHERPA_TTS_RESPONSE_TIMEOUT_S", "12") or "12"),
        )

    def available(self) -> bool:
        return all(os.path.isfile(p) for p in [self.model_path, self.lexicon_path, self.tokens_path])

    def supports_gpu(self) -> bool:
        try:
            import onnxruntime as ort

            providers = set(ort.get_available_providers())
            return "CUDAExecutionProvider" in providers or "TensorrtExecutionProvider" in providers
        except Exception:
            return False

    def prefers_subprocess(self) -> bool:
        return True

    def synthesize(self, text: str, sample_rate: Optional[int] = None) -> Optional[bytes]:
        if not self.available():
            return None
        return self._dispatch(text, sample_rate)

    def _ensure_child(self) -> bool:
        if self._proc is not None and self._proc.poll() is None:
            return True

        helper = Path(__file__).with_name("worker.py")
        base_env = os.environ.copy()
        base_env["PYTHONPATH"] = str(Path(__file__).resolve().parents[2])
        base_env["TTS_MODEL_DIR"] = self.model_dir

        def _launch_with_env(env: dict) -> bool:
            try:
                self._proc = subprocess.Popen(
                    [sys.executable, "-u", str(helper)],
                    stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    env=env,
                )
                return True
            except Exception:
                logger.exception("TTS persistent subprocess launch failed")
                self._proc = None
                return False

        if not _launch_with_env(base_env):
            return False

        ready_line = self._proc.stdout.readline()
        if not ready_line:
            self._kill_child()
            logger.error("TTS child exited before ready signal")
            return False

        try:
            ready = json.loads(ready_line)
        except json.JSONDecodeError:
            self._kill_child()
            logger.error("TTS child sent invalid ready signal: %s", ready_line[:200])
            return False

        if not ready.get("ok"):
            error_text = str(ready.get("error", "unknown"))
            requested_provider = str(base_env.get("SHERPA_TTS_PROVIDER", "cuda")).strip().lower()
            should_retry_cpu = requested_provider in {"cuda", "tensorrt"} and "cpu" not in requested_provider
            self._kill_child()
            if should_retry_cpu:
                retry_env = base_env.copy()
                retry_env["SHERPA_TTS_PROVIDER"] = "cpu"
                logger.warning(
                    "TTS child init failed on provider=%s (%s), retrying with CPU",
                    requested_provider,
                    error_text,
                )
                if _launch_with_env(retry_env):
                    ready_line = self._proc.stdout.readline()
                    if ready_line:
                        try:
                            ready = json.loads(ready_line)
                        except json.JSONDecodeError:
                            ready = {"ok": False, "error": "invalid ready json"}
                        if ready.get("ok"):
                            self._native_sr = ready.get("sr")
                            logger.info(
                                "TTS persistent subprocess ready on CPU (sr=%s, pid=%s)",
                                self._native_sr,
                                self._proc.pid,
                            )
                            return True
                    self._kill_child()
            logger.error("TTS child init failed: %s", error_text)
            return False

        self._native_sr = ready.get("sr")
        logger.info("TTS persistent subprocess ready (sr=%s, pid=%s)", self._native_sr, self._proc.pid)
        return True

    def _dispatch(self, text: str, sample_rate: Optional[int] = None) -> Optional[bytes]:
        with self._lock:
            if not self._ensure_child():
                return None

            req = {"text": text, "sample_rate": sample_rate}
            try:
                self._proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
                self._proc.stdin.flush()
            except Exception:
                logger.exception("TTS write to child failed")
                self._kill_child()
                return None

            if self._proc.stdout is None:
                self._kill_child()
                return None
            ready, _, _ = select.select([self._proc.stdout], [], [], self._response_timeout_s)
            if not ready:
                logger.error("TTS child response timeout after %.1fs", self._response_timeout_s)
                self._kill_child()
                return None
            resp_line = self._proc.stdout.readline()
            if not resp_line:
                logger.error("TTS child closed stdout unexpectedly")
                self._kill_child()
                return None

        try:
            body = json.loads(resp_line)
        except json.JSONDecodeError:
            logger.error("TTS child sent invalid response: %s", resp_line[:200])
            return None

        if not body.get("ok"):
            logger.warning("TTS synthesis failed: %s (%dms)", body.get("error"), body.get("ms", -1))
            return None

        audio_b64 = str(body.get("audio_b64") or "")
        logger.info("TTS synthesized '%s' in %dms (%d bytes b64)", text[:20], body.get("ms", -1), len(audio_b64))
        return base64.b64decode(audio_b64) if audio_b64 else None

    def _kill_child(self):
        if self._proc is None:
            return
        try:
            if self._proc.poll() is None and self._proc.stdin:
                self._proc.stdin.write(b'{"text":""}\n')
                self._proc.stdin.flush()
        except Exception:
            pass
        try:
            if self._proc.poll() is None:
                self._proc.terminate()
                self._proc.wait(timeout=5)
        except Exception:
            try:
                self._proc.kill()
            except Exception:
                pass
        self._proc = None
        self._native_sr = None

    def shutdown(self):
        self._kill_child()

    def __del__(self):
        self._kill_child()
