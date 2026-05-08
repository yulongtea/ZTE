from __future__ import annotations

import collections
import os
import queue
import re
import threading
import time
from typing import Callable, Optional

import numpy as np

from .module import ASRModule


class MicrophoneWakeListener:
    """轻量麦克风监听器。

    负责：
    - PyAudio 采集系统麦克风
    - WebRTC VAD 切段
    - 使用现有 ASRModule 转写
    - 识别到唤醒词后把整句文本交给上层回调
    """

    def __init__(
        self,
        *,
        asr_module: ASRModule,
        on_wake_text: Callable[[str], None],
        wake_word: str = "小智",
    ) -> None:
        self.asr = asr_module
        self.on_wake_text = on_wake_text
        self.wake_word = wake_word

        self.enabled = str(os.getenv("RUNTIME_MIC_ENABLED", "1")).strip().lower() not in {"0", "false", "no"}
        self.sample_rate = 16000
        self.vad_frame_size = 480
        self.vad_aggressiveness = int(os.getenv("RUNTIME_VAD_AGGRESSIVENESS", "3") or "3")
        self.silence_threshold = float(os.getenv("RUNTIME_SILENCE_THRESHOLD", "0.50") or "0.50")
        self.min_speech_duration = float(os.getenv("RUNTIME_MIN_SPEECH_DURATION", "0.25") or "0.25")
        self.max_speech_duration = float(os.getenv("RUNTIME_MAX_SPEECH_DURATION", "12.0") or "12.0")

        self._pa = None
        self._pyaudio = None
        self._vad = None
        self._stream = None
        self._running = False
        self._audio_q: queue.Queue[np.ndarray] = queue.Queue(maxsize=300)
        self._worker_thread: Optional[threading.Thread] = None
        self._hw_buffer = np.array([], dtype=np.float32)
        self._hw_buffer_lock = threading.Lock()
        self._hw_sample_rate = 16000
        self._hw_frame_size = 480
        self._device_index = 0
        self._device_name = "unknown"
        self._busy_dispatch = threading.Lock()
        self._status = {
            "available": False,
            "detail": "microphone listener not started",
            "running": False,
            "error": "",
        }

    def status(self) -> dict:
        return dict(self._status)

    def start(self) -> None:
        if not self.enabled:
            self._status.update(
                {
                    "available": False,
                    "detail": "microphone listener disabled by RUNTIME_MIC_ENABLED",
                    "running": False,
                    "error": "",
                }
            )
            return
        if self._running:
            return
        try:
            import pyaudio
            import webrtcvad

            self._pyaudio = pyaudio
            self._vad = webrtcvad.Vad(self.vad_aggressiveness)
            self._pa = pyaudio.PyAudio()
            self._device_index = self._select_input_device()
            self._device_name = self._get_device_name(self._device_index)
            self._hw_sample_rate = self._probe_sample_rate(self._device_index)
            self._hw_frame_size = max(160, int(self._hw_sample_rate * 0.03))
            self._running = True
            self._worker_thread = threading.Thread(
                target=self._loop,
                name="runtime-microphone-listener",
                daemon=True,
            )
            self._worker_thread.start()
            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self._hw_sample_rate,
                input=True,
                input_device_index=self._device_index,
                frames_per_buffer=self._hw_frame_size,
                stream_callback=self._audio_callback,
            )
            self._stream.start_stream()
            self._status.update(
                {
                    "available": True,
                    "detail": f"system microphone (PyAudio/ALSA) [{self._device_index}] {self._device_name} @ {self._hw_sample_rate}Hz",
                    "running": True,
                    "error": "",
                }
            )
        except Exception as exc:
            self._running = False
            self._status.update(
                {
                    "available": False,
                    "detail": "microphone listener init failed",
                    "running": False,
                    "error": str(exc),
                }
            )
            self.stop()

    def stop(self) -> None:
        self._running = False
        stream = self._stream
        if stream is not None:
            try:
                stream.stop_stream()
            except Exception:
                pass
            try:
                stream.close()
            except Exception:
                pass
        self._stream = None
        thread = self._worker_thread
        if thread is not None:
            thread.join(timeout=2.0)
        self._worker_thread = None
        pa = self._pa
        if pa is not None:
            try:
                pa.terminate()
            except Exception:
                pass
        self._pa = None
        if self._status.get("running"):
            self._status["running"] = False

    def _audio_callback(self, in_data, frame_count, time_info, status):
        try:
            audio_hw = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
            audio = self._resample(audio_hw, self._hw_sample_rate, self.sample_rate)
            with self._hw_buffer_lock:
                self._hw_buffer = np.concatenate([self._hw_buffer, audio])
                while len(self._hw_buffer) >= self.vad_frame_size:
                    chunk = self._hw_buffer[: self.vad_frame_size]
                    self._hw_buffer = self._hw_buffer[self.vad_frame_size :]
                    try:
                        self._audio_q.put_nowait(chunk.copy())
                    except queue.Full:
                        pass
        except Exception:
            pass
        return (None, self._pyaudio.paContinue)

    def _loop(self) -> None:
        pre_buffer: collections.deque[np.ndarray] = collections.deque(maxlen=10)
        in_speech = False
        speech_chunks: list[np.ndarray] = []
        silence_frames = 0
        speech_started_at = 0.0

        while self._running:
            try:
                chunk = self._audio_q.get(timeout=0.2)
            except queue.Empty:
                continue

            speech = self._detect_speech(chunk)
            if not in_speech:
                pre_buffer.append(chunk)
                if speech:
                    in_speech = True
                    speech_started_at = time.time()
                    speech_chunks = list(pre_buffer)
                    silence_frames = 0
                continue

            speech_chunks.append(chunk)
            if speech:
                silence_frames = 0
            else:
                silence_frames += 1

            speech_duration = len(speech_chunks) * self.vad_frame_size / float(self.sample_rate)
            if (
                silence_frames * self.vad_frame_size / float(self.sample_rate) >= self.silence_threshold
                or speech_duration >= self.max_speech_duration
            ):
                self._process_segment(speech_chunks, speech_started_at)
                in_speech = False
                speech_chunks = []
                silence_frames = 0
                pre_buffer.clear()

    def _process_segment(self, chunks: list[np.ndarray], started_at: float) -> None:
        if not chunks:
            return
        audio = np.concatenate(chunks, axis=0).reshape(-1).astype(np.float32)
        if len(audio) / float(self.sample_rate) < self.min_speech_duration:
            return
        result = self.asr.transcribe_array(audio, sample_rate=self.sample_rate)
        text = str(result.get("text") or "").strip()
        if not text:
            return
        if not self._contains_wake_word(text):
            return
        if not self._busy_dispatch.acquire(blocking=False):
            return
        try:
            self.on_wake_text(text)
        finally:
            self._busy_dispatch.release()

    def _contains_wake_word(self, text: str) -> bool:
        compact = re.sub(r"\s+", "", str(text or ""))
        return bool(re.search(r"(小智|小志|小知|小枝)", compact))

    def _detect_speech(self, audio: np.ndarray) -> bool:
        try:
            audio_int16 = (audio * 32767).astype(np.int16)
            if len(audio_int16) < self.vad_frame_size:
                audio_int16 = np.pad(audio_int16, (0, self.vad_frame_size - len(audio_int16)), "constant")
            elif len(audio_int16) > self.vad_frame_size:
                audio_int16 = audio_int16[: self.vad_frame_size]
            return bool(self._vad.is_speech(audio_int16.tobytes(), self.sample_rate))
        except Exception:
            return False

    def _select_input_device(self) -> int:
        preferred = os.getenv("AUDIO_INPUT_DEVICE_INDEX")
        if preferred is not None:
            return int(preferred)
        for idx in range(self._pa.get_device_count()):
            info = self._pa.get_device_info_by_index(idx)
            if info.get("maxInputChannels", 0) > 0:
                name = str(info.get("name") or "")
                if any(token in name for token in ("UAC", "USB", "hw:", "Mic", "microphone")):
                    return idx
        try:
            return int(self._pa.get_default_input_device_info()["index"])
        except Exception:
            return 0

    def _get_device_name(self, idx: int) -> str:
        try:
            return str(self._pa.get_device_info_by_index(idx).get("name") or "?")
        except Exception:
            return "?"

    def _probe_sample_rate(self, device_index: int) -> int:
        for rate in [16000, 48000, 44100, 32000, 22050, 8000]:
            try:
                self._pa.is_format_supported(
                    rate,
                    input_device=device_index,
                    input_channels=1,
                    input_format=self._pyaudio.paInt16,
                )
                return rate
            except Exception:
                continue
        info = self._pa.get_device_info_by_index(device_index)
        return int(info.get("defaultSampleRate") or 16000)

    @staticmethod
    def _resample(audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        if orig_sr == target_sr:
            return audio
        ratio = target_sr / float(orig_sr)
        n_new = max(1, int(len(audio) * ratio))
        indices = np.linspace(0, len(audio) - 1, n_new)
        return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)

