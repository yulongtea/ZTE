from __future__ import annotations

import os
import threading
import wave
from glob import glob
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np


class SenseVoiceAsrWorker:
    """SenseVoice ASR 执行器（沿用原有识别逻辑）。"""

    def __init__(self, asr_model_path: str = "models/sensevoice-small-onnx-quant/model_quant.onnx") -> None:
        self.asr_model_path = self._resolve_asr_model_path(asr_model_path)
        self.asr_session = None
        self._transcribe_lock = threading.Lock()
        self._load_models()

    def _resolve_asr_model_path(self, asr_model_path: str) -> str:
        project_root = str(Path(__file__).resolve().parents[4])

        candidates = [
            asr_model_path,
            os.path.join(project_root, "models/sensevoice-small-onnx-quant/model_quant.onnx"),
            "models/sensevoice-small-onnx-quant/model_quant.onnx",
            "../models/sensevoice-small-onnx-quant/model_quant.onnx",
        ]

        for path in candidates:
            if path and os.path.exists(path):
                print(f"Found ASR model: {path}")
                return path

        search_patterns = [
            os.path.join(project_root, "models/*sensevoice*/**/*.onnx"),
            "models/*sensevoice*/**/*.onnx",
            "../models/*sensevoice*/**/*.onnx",
        ]

        for pattern in search_patterns:
            asr_candidates = sorted(glob(pattern, recursive=True))
            if asr_candidates:
                print(f"Found ASR model via search: {asr_candidates[0]}")
                return asr_candidates[0]

        print(f"Warning: ASR model not found, using default path: {asr_model_path}")
        return asr_model_path

    def _load_models(self) -> None:
        try:
            if os.path.exists(self.asr_model_path):
                self.asr_session = True
                print(f"SenseVoice ASR模型已就绪: {self.asr_model_path}")
            else:
                print(f"ASR模型不存在: {self.asr_model_path}")
        except Exception as exc:
            print(f"音频模型加载失败: {exc}")

    def transcribe(self, audio_data: np.ndarray, sample_rate: int = 16000) -> Dict[str, Any]:
        if not self.asr_session:
            return {
                "text": "",
                "language": "zh",
                "error": "ASR模型未加载",
            }

        try:
            with self._transcribe_lock:
                return self._transcribe_sensevoice(audio_data, sample_rate)
        except Exception as exc:
            print(f"ASR处理错误: {exc}")
            import traceback

            traceback.print_exc()
            return {
                "text": "",
                "language": "zh",
                "error": str(exc),
            }

    def _transcribe_sensevoice(self, audio_data: np.ndarray, sample_rate: int = 16000) -> Dict[str, Any]:
        try:
            from funasr_onnx import SenseVoiceSmall
            from funasr_onnx.utils.postprocess_utils import rich_transcription_postprocess

            model_dir = os.path.dirname(self.asr_model_path)

            if not hasattr(self, "_sensevoice_model"):
                preferred_device = self._preferred_device_id()
                intra_threads = int(os.getenv("SENSEVOICE_THREADS", "4") or "4")
                try:
                    self._sensevoice_model = SenseVoiceSmall(
                        model_dir,
                        batch_size=10,
                        device_id=preferred_device,
                        intra_op_num_threads=intra_threads,
                        quantize=True,
                    )
                    self._sensevoice_device_id = preferred_device
                    print(f"SenseVoice initialized on device_id={preferred_device}")
                except Exception:
                    if str(preferred_device) != "-1":
                        self._sensevoice_model = SenseVoiceSmall(
                            model_dir,
                            batch_size=10,
                            device_id="-1",
                            intra_op_num_threads=intra_threads,
                            quantize=True,
                        )
                        self._sensevoice_device_id = "-1"
                        print("SenseVoice GPU init failed, fell back to CPU")
                    else:
                        raise

            if sample_rate != 16000:
                from scipy import signal

                number_of_samples = round(len(audio_data) * float(16000) / sample_rate)
                audio_data = signal.resample(audio_data, number_of_samples)

            audio_data = audio_data.astype(np.float32)
            res = self._sensevoice_model(audio_data, language="auto", use_itn=True)

            if res and len(res) > 0:
                text = rich_transcription_postprocess(res[0])
                return {
                    "text": text,
                    "language": "zh",
                    "confidence": 0.95,
                    "engine": "sensevoice-onnx",
                }

            return {
                "text": "",
                "language": "zh",
                "error": "SenseVoice returned empty",
            }

        except ImportError as exc:
            return {
                "text": "",
                "language": "zh",
                "error": f"缺少 funasr-onnx 库: {exc}",
            }
        except Exception as exc:
            import traceback

            traceback.print_exc()
            return {
                "text": "",
                "language": "zh",
                "error": f"SenseVoice推理失败: {exc}",
            }

    def _preferred_device_id(self) -> str:
        configured = os.getenv("SENSEVOICE_DEVICE_ID", "").strip()
        if configured:
            return configured
        try:
            import onnxruntime as ort

            providers = set(ort.get_available_providers())
            if "CUDAExecutionProvider" in providers or "TensorrtExecutionProvider" in providers:
                return "0"
        except Exception:
            pass
        return "-1"

    def process_audio_stream(self, audio_chunk: bytes, sample_rate: int = 16000) -> Optional[str]:
        try:
            audio_data = np.frombuffer(audio_chunk, dtype=np.int16)
            audio_data = audio_data.astype(np.float32) / 32768.0
            result = self.transcribe(audio_data, sample_rate)
            return result.get("text", "")
        except Exception as exc:
            print(f"音频流处理错误: {exc}")
            return None


class ASRModule:
    """ASR 模块（保留原 SenseVoice 逻辑，仅做架构封装）。"""

    def __init__(self, asr_model_path: str = "models/sensevoice-small-onnx-quant/model_quant.onnx") -> None:
        self._worker = SenseVoiceAsrWorker(asr_model_path=asr_model_path)

    def transcribe_array(self, audio_data: np.ndarray, sample_rate: int = 16000) -> Dict[str, Any]:
        return self._worker.transcribe(audio_data=audio_data, sample_rate=sample_rate)

    def transcribe_file(self, audio_path: str | Path) -> Dict[str, Any]:
        path = Path(audio_path)
        if not path.exists():
            return {"text": "", "language": "zh", "error": f"音频文件不存在: {path}"}

        suffix = path.suffix.lower()
        if suffix != ".wav":
            return {
                "text": "",
                "language": "zh",
                "error": f"当前仅支持 WAV 输入，收到: {suffix or 'unknown'}",
            }

        with wave.open(str(path), "rb") as wf:
            channels = wf.getnchannels()
            sample_rate = wf.getframerate()
            sample_width = wf.getsampwidth()
            frames = wf.readframes(wf.getnframes())

        if sample_width != 2:
            return {
                "text": "",
                "language": "zh",
                "error": f"仅支持 16-bit PCM WAV，当前 sample_width={sample_width}",
            }

        pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32)
        if channels > 1:
            pcm = pcm.reshape(-1, channels).mean(axis=1)
        pcm = pcm / 32768.0
        return self.transcribe_array(pcm, sample_rate=sample_rate)


# 兼容旧命名，便于测试脚本平滑迁移。
AudioPipeline = SenseVoiceAsrWorker
