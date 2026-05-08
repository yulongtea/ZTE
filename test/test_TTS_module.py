#!/usr/bin/env python3
"""
TTS 模块独立测试 — 支持 Piper / Kokoro / SherpaONNX 三种引擎
不导入 app 包，不触发 bootstrap_runtime

用法:
  python test/test_TTS_module.py --engine piper "你好世界"
  python test/test_TTS_module.py --engine kokoro              # 交互模式
  python test/test_TTS_module.py --engine piper --batch       # 批量测试
  python test/test_TTS_module.py --engine kokoro --batch
"""
from __future__ import annotations

import io
import os
import sys
import time
import wave
from pathlib import Path
from typing import Optional

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MODELS_DIR = PROJECT_ROOT / "models"

# ── 颜色 ──────────────────────────────────────────────────

C_RESET = "\033[0m"
C_BOLD  = "\033[1m"
C_GREEN = "\033[92m"
C_RED   = "\033[91m"
C_CYAN  = "\033[96m"

def ok(msg):   print(f"  {C_GREEN}OK{C_RESET} {msg}")
def fail(msg): print(f"  {C_RED}XX{C_RESET} {msg}")


# ── WAV 工具 ──────────────────────────────────────────────

def samples_to_wav(samples: np.ndarray, sample_rate: int) -> bytes:
    audio_int16 = (np.clip(samples, -1.0, 1.0) * 32767).astype(np.int16)
    with io.BytesIO() as buf:
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sample_rate)
            wf.writeframes(audio_int16.tobytes())
        return buf.getvalue()

def wav_info(wav_bytes: bytes) -> dict:
    try:
        with io.BytesIO(wav_bytes) as buf:
            with wave.open(buf, "rb") as wf:
                sr = wf.getframerate()
                n = wf.getnframes()
                raw = wf.readframes(n)
        audio = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
        return {
            "valid": True,
            "sample_rate": sr,
            "duration": n / sr if sr else 0,
            "size_kb": len(wav_bytes) / 1024,
            "peak": float(np.max(np.abs(audio))),
            "rms": float(np.sqrt(np.mean(audio ** 2))),
        }
    except Exception as e:
        return {"valid": False, "error": str(e)}


# ── Piper 引擎 ───────────────────────────────────────────

class PiperEngine:
    """基于 piper-tts 的封装"""

    def __init__(self, model_dir: str):
        from piper import PiperVoice

        model_path = Path(model_dir)
        onnx_file = None
        config_file = None
        for f in model_path.iterdir():
            if f.suffix == ".onnx":
                onnx_file = f
            if f.suffix == ".json":
                config_file = f

        if onnx_file is None:
            raise FileNotFoundError(f"找不到 .onnx 模型: {model_dir}")

        self._voice = PiperVoice.load(str(onnx_file), config_path=str(config_file) if config_file else None)
        self.sample_rate = self._voice.config.sample_rate
        self.num_speakers = 1
        self.name = "Piper"

    def synthesize(self, text: str, sid: int = 0, speed: float = 1.0) -> Optional[bytes]:
        if not text.strip():
            return None
        from piper.config import SynthesisConfig
        config = SynthesisConfig(length_scale=1.0 / speed if speed > 0 else 1.0)
        with io.BytesIO() as buf:
            with wave.open(buf, "wb") as wf:
                self._voice.synthesize_wav(text, wf, syn_config=config)
            return buf.getvalue()


# ── Kokoro 引擎 ──────────────────────────────────────────

class KokoroEngine:
    """基于 kokoro-onnx 的封装，用 pypinyin 做 G2P"""

    def __init__(self, model_dir: str):
        from kokoro_onnx import Kokoro
        from pypinyin import pinyin as _pinyin, Style

        model_path = Path(model_dir)
        onnx_file = None
        voices_file = None
        config_file = None
        for f in model_path.iterdir():
            if f.suffix == ".onnx":
                onnx_file = f
            elif f.suffix == ".bin":
                voices_file = f
            elif f.name == "config.json":
                config_file = f

        if onnx_file is None or voices_file is None:
            raise FileNotFoundError(f"找不到 kokoro 模型文件: {model_dir}")

        kwargs = {}
        if config_file:
            kwargs["vocab_config"] = str(config_file)

        self._kokoro = Kokoro(str(onnx_file), str(voices_file), **kwargs)
        self._pinyin_fn = _pinyin
        self._style = Style
        self.sample_rate = 24000
        self.num_speakers = 8
        self.name = "Kokoro"

    def synthesize(self, text: str, sid: int = 0, speed: float = 1.0) -> Optional[bytes]:
        if not text.strip():
            return None
        voices = ["zf_001", "zf_xiaobei", "zf_xiaoni", "zf_xiaoxiao",
                   "zm_yunjian", "zm_yunxi", "zm_yunxia", "zm_yunyang"]
        voice = voices[sid % len(voices)]
        pinyins = self._pinyin_fn(text, style=self._style.TONE3, heteronym=False)
        phoneme_str = ' '.join(p[0] for p in pinyins)
        samples, sr = self._kokoro.create(phoneme_str, voice=voice, speed=speed, is_phonemes=True)
        if isinstance(samples, np.ndarray):
            audio = samples
        else:
            audio = np.array(samples, dtype=np.float32)
        if len(audio) == 0:
            return None
        if np.max(np.abs(audio)) > 1.0:
            audio = audio / np.max(np.abs(audio))
        return samples_to_wav(audio, sr)


# ── SherpaONNX 引擎（原版保留）──────────────────────────

class SherpaEngine:
    """基于 sherpa_onnx.OfflineTts 的封装"""

    def __init__(self, model_dir: str, provider: str = "cuda", threads: int = 4):
        import sherpa_onnx

        vits = sherpa_onnx.OfflineTtsVitsModelConfig(
            model=os.path.join(model_dir, "model.onnx"),
            tokens=os.path.join(model_dir, "tokens.txt"),
            lexicon=os.path.join(model_dir, "lexicon.txt"),
            noise_scale=0.667,
            noise_scale_w=0.8,
            length_scale=1.0,
        )
        model_config = sherpa_onnx.OfflineTtsModelConfig(
            vits=vits, num_threads=threads, provider=provider,
        )
        tts_config = sherpa_onnx.OfflineTtsConfig(model=model_config)
        if not tts_config.validate():
            raise RuntimeError("TTS 配置校验失败")

        self._tts = sherpa_onnx.OfflineTts(tts_config)
        self.sample_rate = self._tts.sample_rate
        self.num_speakers = self._tts.num_speakers
        self.name = "SherpaONNX"

    def synthesize(self, text: str, sid: int = 0, speed: float = 1.0) -> Optional[bytes]:
        if not text.strip():
            return None
        audio = self._tts.generate(text, sid=sid, speed=speed)
        samples = np.array(audio.samples, dtype=np.float32)
        if len(samples) == 0:
            return None
        return samples_to_wav(samples, audio.sample_rate)


# ── 引擎工厂 ─────────────────────────────────────────────

ENGINES = {
    "piper":   (PiperEngine,   MODELS_DIR / "piper-zh_CN-huayan-medium"),
    "kokoro":  (KokoroEngine,  MODELS_DIR / "kokoro-v1.1-zh"),
    "sherpa":  (SherpaEngine,  MODELS_DIR / "vits-meto-tts-zh_en"),
}

def create_engine(name: str, provider: str = "cpu") -> object:
    cls, default_dir = ENGINES[name]
    if name == "sherpa":
        return cls(str(default_dir), provider=provider)
    return cls(str(default_dir))


# ── 交互模式 ──────────────────────────────────────────────

def interactive_mode(tts, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    idx = 0

    print(f"\n  {C_BOLD}输入文本回车合成，q 退出{C_RESET}\n")

    while True:
        try:
            text = input(f"  {C_CYAN}{tts.name}>{C_RESET} ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if text.lower() in ("q", "quit", "exit"):
            break
        if not text:
            continue

        t0 = time.time()
        wav = tts.synthesize(text)
        ms = int((time.time() - t0) * 1000)

        if wav is None:
            fail(f"合成失败 ({ms}ms)")
            continue

        idx += 1
        path = out_dir / f"tts_{idx:03d}.wav"
        path.write_bytes(wav)
        info = wav_info(wav)
        ok(f"{ms}ms | {info['duration']:.2f}s | {info['size_kb']:.0f}KB | {path}")


# ── 批量测试 ──────────────────────────────────────────────

TEST_CASES = [
    ("我是",                                "超短句"),
    ("你好",                                "短句"),
    ("今天天气怎么样？",                     "问句"),
    ("检测到跌倒风险，正在通知家属。",       "告警"),
    ("该吃药了，降压药两片，温水送服。",     "提醒"),
    ("心率120，血氧98，体温37度2。",         "健康"),
]


def batch_test(tts, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    results = []

    print()
    for i, (text, label) in enumerate(TEST_CASES):
        print(f"  [{i+1}/{len(TEST_CASES)}] {label}: \"{text}\"")
        t0 = time.time()
        wav = tts.synthesize(text)
        ms = int((time.time() - t0) * 1000)

        if wav is None:
            fail(f"合成失败 ({ms}ms)")
            continue

        path = out_dir / f"{i+1:02d}_{label}.wav"
        path.write_bytes(wav)
        info = wav_info(wav)
        ok(f"{ms}ms | {info['duration']:.2f}s | 峰值{info['peak']:.2f} | {path.name}")
        results.append(ms)

    if results:
        print(f"\n  {C_BOLD}结果: {len(results)}/{len(TEST_CASES)} 成功{C_RESET}")
        print(f"  延迟: 平均 {sum(results)/len(results):.0f}ms | 最快 {min(results)}ms | 最慢 {max(results)}ms")


# ── Main ──────────────────────────────────────────────────

def main():
    import argparse
    engine_list = "/".join(ENGINES.keys())
    parser = argparse.ArgumentParser(description=f"TTS 独立测试 ({engine_list})")
    parser.add_argument("text", nargs="?", default=None, help="要合成的文本")
    parser.add_argument("--engine", "-e", type=str, default="piper",
                        choices=list(ENGINES.keys()), help="TTS 引擎 (默认 piper)")
    parser.add_argument("--batch", action="store_true", help="批量测试")
    parser.add_argument("--provider", type=str, default="cpu", help="推理后端 cuda/cpu (仅 sherpa)")
    parser.add_argument("--sid", type=int, default=0, help="说话人 ID")
    parser.add_argument("--speed", type=float, default=1.0, help="语速倍率")
    args = parser.parse_args()

    print(f"\n{C_BOLD}{'═' * 50}{C_RESET}")
    print(f"{C_BOLD}  TTS 模块独立测试 — {args.engine.upper()}{C_RESET}")
    print(f"{C_BOLD}{'═' * 50}{C_RESET}\n")

    _, model_dir = ENGINES[args.engine]
    out_dir = PROJECT_ROOT / "var" / f"tts_test_{args.engine}"

    print(f"  引擎: {C_CYAN}{args.engine}{C_RESET}")
    print(f"  模型: {C_CYAN}{model_dir}{C_RESET}")

    if not model_dir.exists():
        fail(f"模型目录不存在: {model_dir}")
        print(f"  请先下载模型文件到 {model_dir}")
        return

    t0 = time.time()
    try:
        tts = create_engine(args.engine, args.provider)
        ok(f"引擎就绪 ({int((time.time()-t0)*1000)}ms) | 采样率 {tts.sample_rate}Hz | {tts.num_speakers} 说话人")
    except Exception as e:
        fail(f"引擎加载失败: {e}")
        return

    # 直接文本
    if args.text:
        print(f"\n  合成: \"{args.text}\"")
        t0 = time.time()
        wav = tts.synthesize(args.text, sid=args.sid, speed=args.speed)
        ms = int((time.time() - t0) * 1000)

        if wav is None:
            fail(f"合成失败 ({ms}ms)")
            return

        out_dir.mkdir(parents=True, exist_ok=True)
        path = out_dir / "tts_direct.wav"
        path.write_bytes(wav)
        info = wav_info(wav)
        ok(f"{ms}ms | {info['duration']:.2f}s | {info['size_kb']:.0f}KB | {path}")
        return

    # 批量
    if args.batch:
        batch_test(tts, out_dir)
        return

    # 交互
    interactive_mode(tts, out_dir)


if __name__ == "__main__":
    main()
