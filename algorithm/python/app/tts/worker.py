"""常驻 TTS 子进程。

协议（每行一个 JSON）:
  请求: {"text": "你好", "sample_rate": null}
  响应: {"ok": true, "audio_b64": "...", "ms": 123}
  错误: {"ok": false, "error": "..."}
  退出: {"text": ""}

主进程关闭 stdin 或发送 text="" 即可让子进程退出。
"""
from __future__ import annotations

import base64
import io
import json
import os
import sys
import time
import wave

import numpy as np
import sherpa_onnx


def _load_engine(provider: str) -> sherpa_onnx.OfflineTts:
    threads = int(os.getenv("SHERPA_TTS_THREADS", "4") or "4")
    model_dir = os.getenv("TTS_MODEL_DIR", "models/vits-meto-tts-zh_en")

    vits = sherpa_onnx.OfflineTtsVitsModelConfig(
        model=os.path.join(model_dir, "model.onnx"),
        tokens=os.path.join(model_dir, "tokens.txt"),
        lexicon=os.path.join(model_dir, "lexicon.txt"),
        noise_scale=float(os.getenv("MELO_TTS_NOISE_SCALE", "0.667")),
        noise_scale_w=float(os.getenv("MELO_TTS_NOISE_SCALE_W", "0.8")),
        length_scale=float(os.getenv("MELO_TTS_LENGTH_SCALE", "1.0")),
    )
    model_config = sherpa_onnx.OfflineTtsModelConfig(
        vits=vits,
        num_threads=threads,
        provider=provider,
    )
    tts_config = sherpa_onnx.OfflineTtsConfig(model=model_config)
    return sherpa_onnx.OfflineTts(tts_config)


def _synthesize(tts: sherpa_onnx.OfflineTts, text: str, sample_rate: int | None) -> bytes | None:
    audio = tts.generate(text, sid=0, speed=1.0)
    samples = np.array(audio.samples, dtype=np.float32)
    if len(samples) == 0:
        return None

    audio_int16 = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    native_sr = tts.sample_rate
    target_sr = sample_rate or native_sr

    if native_sr != target_sr:
        from scipy import signal

        num = round(len(audio_int16) * target_sr / native_sr)
        audio_int16 = signal.resample(audio_int16.astype(np.float32), num).astype(np.int16)

    with io.BytesIO() as buf:
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(target_sr)
            wf.writeframes(audio_int16.tobytes())
        return buf.getvalue()


def main() -> int:
    provider = os.getenv("SHERPA_TTS_PROVIDER", "cuda").strip().lower()
    try:
        tts = _load_engine(provider)
    except Exception as exc:
        sys.stdout.write(json.dumps({"ok": False, "error": f"engine init failed: {exc}"}) + "\n")
        sys.stdout.flush()
        return 1

    sys.stdout.write(json.dumps({"ok": True, "sr": tts.sample_rate}) + "\n")
    sys.stdout.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue

        text = str(req.get("text", "")).strip()
        if not text:
            break

        sample_rate = req.get("sample_rate")
        t0 = time.time()
        try:
            wav = _synthesize(tts, text, sample_rate)
            ms = int((time.time() - t0) * 1000)
            if wav:
                b64 = base64.b64encode(wav).decode("ascii")
                resp = {"ok": True, "audio_b64": b64, "ms": ms}
            else:
                resp = {"ok": False, "error": "empty output", "ms": ms}
        except Exception as exc:
            ms = int((time.time() - t0) * 1000)
            resp = {"ok": False, "error": str(exc), "ms": ms}

        sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
        sys.stdout.flush()

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
