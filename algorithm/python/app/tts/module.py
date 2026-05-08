from __future__ import annotations

from pathlib import Path
from typing import Optional

from .engine import SherpaOnnxTTS
from .text_normalizer import normalize_for_tts


class TTSModule:
    """TTS 模块（保留原 SherpaONNX 逻辑，仅做架构封装）。"""

    def __init__(self, model_dir: str = "models/vits-meto-tts-zh_en") -> None:
        self._engine = SherpaOnnxTTS(model_dir=model_dir)

    def available(self) -> bool:
        return self._engine.available()

    def synthesize(self, text: str) -> Optional[bytes]:
        normalized = normalize_for_tts(text)
        if not normalized:
            return None
        return self._engine.synthesize(text=normalized)

    def synthesize_to_file(self, text: str, output_path: str | Path) -> Optional[Path]:
        wav_bytes = self.synthesize(text)
        if not wav_bytes:
            return None
        path = Path(output_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(wav_bytes)
        return path

    def shutdown(self) -> None:
        self._engine.shutdown()
