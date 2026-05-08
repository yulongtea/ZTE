#!/usr/bin/env python3
"""
ASR 模块实时麦克风测试
打开麦克风 → WebRTC VAD 切段 → SenseVoice ASR 转写 → 唤醒词检测
终端实时呈现：唤醒词、VAD 启动时间、识别文本、总耗时
使用 ZTC conda 环境运行
"""
from __future__ import annotations

import collections
import os
import re
import sys
import time
import queue
import signal
import threading
import numpy as np
from pathlib import Path
from typing import Optional, List

# 项目路径
PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))


# ── ANSI 颜色 ──────────────────────────────────────────────
C_RESET  = "\033[0m"
C_BOLD   = "\033[1m"
C_GREEN  = "\033[92m"
C_YELLOW = "\033[93m"
C_RED    = "\033[91m"
C_CYAN   = "\033[96m"
C_DIM    = "\033[2m"
C_MAGENTA = "\033[95m"


def banner(title: str):
    w = 64
    print(f"\n{C_BOLD}{C_CYAN}┌{'─' * w}┐{C_RESET}")
    print(f"{C_BOLD}{C_CYAN}│{C_RESET} {C_BOLD}{title}{' ' * (w - len(title) - 2)}{C_RESET} {C_BOLD}{C_CYAN}│{C_RESET}")
    print(f"{C_BOLD}{C_CYAN}└{'─' * w}┘{C_RESET}\n")


def ok(msg):    print(f"  {C_GREEN}✔{C_RESET} {msg}")
def warn(msg):  print(f"  {C_YELLOW}⚠{C_RESET} {msg}")
def fail(msg):  print(f"  {C_RED}✘{C_RESET} {msg}")
def info(msg):  print(f"  {C_DIM}{msg}{C_RESET}")


# ── 唤醒词检测（复用项目逻辑） ─────────────────────────────
def consume_wake_word(text: str, wake_word: str) -> tuple[bool, str]:
    cleaned = str(text or "").strip()
    if not cleaned:
        return False, ""
    compact = re.sub(r"\s+", "", cleaned)
    # 匹配同音字：小智、小志、小知、小枝
    match = re.search(r"(小智|小志|小知|小枝)", compact)
    if not match:
        return False, ""
    idx = match.end()
    remainder = compact[idx:]
    remainder = remainder.lstrip("，,。！？!?:：、 ")
    return True, remainder


# ── 实时麦克风 ASR 测试器 ─────────────────────────────────
class MicASRTester:
    """打开麦克风，实时 VAD + ASR，展示全链路指标"""

    def __init__(self):
        self.sample_rate = 16000
        self.vad_frame_size = 480          # 30ms @ 16kHz
        self.vad_aggressiveness = int(os.getenv("RUNTIME_VAD_AGGRESSIVENESS", "3"))
        self.silence_threshold = float(os.getenv("RUNTIME_SILENCE_THRESHOLD", "0.50"))
        self.active_silence_threshold = float(os.getenv("RUNTIME_ACTIVE_SILENCE_THRESHOLD", "0.45"))
        self.min_speech_duration = float(os.getenv("RUNTIME_MIN_SPEECH_DURATION", "0.20"))
        self.max_speech_duration = 30.0
        self.endpoint_hold_seconds = float(os.getenv("RUNTIME_ENDPOINT_HOLD_SECONDS", "1.05"))
        self.wake_word = os.getenv("RUNTIME_WAKE_WORD", "小智").strip() or "小智"
        self.session_window_seconds = float(os.getenv("RUNTIME_SESSION_WINDOW_SECONDS", "15.0"))

        self._vad = None
        self._pa = None
        self._stream = None
        self._audio_q: queue.Queue = queue.Queue(maxsize=300)
        self._hw_sample_rate: Optional[int] = None
        self._hw_frame_size: Optional[int] = None
        self._hw_buffer = np.array([], dtype=np.float32)
        self._hw_buffer_lock = threading.Lock()

        # 10 帧 * 30ms = 300ms 前置缓冲，防止吞字头
        self._pre_speech_buffer: collections.deque = collections.deque(maxlen=10)

        # 状态
        self._in_speech = False
        self._speech_chunks: List[np.ndarray] = []
        self._silence_frames = 0
        self._speech_frames = 0
        self._current_segment_started_ms: Optional[float] = None

        # 会话
        self._session_active = False
        self._session_id: Optional[str] = None
        self._session_started_at = 0.0
        self._session_deadline = 0.0
        self._pending_text = ""
        self._pending_since = 0.0

        # ASR 模型
        self._asr_model = None
        self._asr_worker = None

        # 统计
        self._turns: List[dict] = []
        self._running = False

    # ── 初始化 ──────────────────────────────────────────

    def init_vad(self) -> bool:
        try:
            import webrtcvad
            self._vad = webrtcvad.Vad(self.vad_aggressiveness)
            ok(f"WebRTC VAD 初始化成功 (aggressiveness={self.vad_aggressiveness})")
            return True
        except ImportError:
            fail("webrtcvad 未安装 (pip install webrtcvad)")
            return False

    def init_asr(self) -> bool:
        banner("SenseVoice ASR 模型加载")
        t0 = time.time()
        try:
            from app.asr import AudioPipeline as AsrWorker
            self._asr_worker = AsrWorker()
            model_path = self._asr_worker.asr_model_path
            model_size = os.path.getsize(model_path) / (1024 * 1024)
            load_ms = int((time.time() - t0) * 1000)
            print(f"  模型路径: {C_CYAN}{model_path}{C_RESET}")
            print(f"  模型大小: {C_CYAN}{model_size:.1f} MB{C_RESET}")
            info(f"AsrWorker 初始化: {load_ms} ms")

            # 实例化 SenseVoice
            t1 = time.time()
            from funasr_onnx import SenseVoiceSmall
            model_dir = os.path.dirname(model_path)
            self._asr_model = SenseVoiceSmall(model_dir, batch_size=10, quantize=True)
            init_ms = int((time.time() - t1) * 1000)
            ok(f"SenseVoice 模型实例化完成 ({init_ms} ms)")
            return True
        except Exception as e:
            fail(f"ASR 模型加载失败: {e}")
            return False

    def init_mic(self) -> bool:
        banner("麦克风初始化")
        try:
            import pyaudio

            self._pa = pyaudio.PyAudio()
            device_index = self._select_input_device()
            self._hw_sample_rate = self._probe_sample_rate(device_index)
            needs_resample = self._hw_sample_rate != self.sample_rate
            self._hw_frame_size = int(self._hw_sample_rate * 0.03)

            print(f"  输入设备: [{device_index}] {self._get_device_name(device_index)}")
            print(f"  硬件采样率: {self._hw_sample_rate} Hz")
            print(f"  ASR 采样率:  {self.sample_rate} Hz")
            print(f"  需要重采样: {needs_resample}")
            print(f"  帧大小: {self._hw_frame_size} samples ({self._hw_frame_size / self._hw_sample_rate * 1000:.0f}ms)")

            hw_sr = self._hw_sample_rate
            target_sr = self.sample_rate
            vad_frame_size = self.vad_frame_size
            audio_q = self._audio_q
            buf_lock = self._hw_buffer_lock

            def callback(in_data, frame_count, time_info, status):
                if status:
                    return (None, pyaudio.paContinue)
                try:
                    audio_hw = np.frombuffer(in_data, dtype=np.int16).astype(np.float32) / 32768.0
                    if needs_resample:
                        audio_hw = self._resample(audio_hw, hw_sr, target_sr)
                    with buf_lock:
                        self._hw_buffer = np.concatenate([self._hw_buffer, audio_hw])
                        while len(self._hw_buffer) >= vad_frame_size:
                            chunk = self._hw_buffer[:vad_frame_size]
                            self._hw_buffer = self._hw_buffer[vad_frame_size:]
                            try:
                                audio_q.put_nowait(chunk.reshape(-1, 1))
                            except queue.Full:
                                pass
                except Exception:
                    pass
                return (None, pyaudio.paContinue)

            self._stream = self._pa.open(
                format=pyaudio.paInt16,
                channels=1,
                rate=self._hw_sample_rate,
                input=True,
                input_device_index=device_index,
                frames_per_buffer=self._hw_frame_size,
                stream_callback=callback,
            )
            self._stream.start_stream()
            ok(f"麦克风已启动 (PyAudio/ALSA)")
            return True

        except Exception as e:
            fail(f"麦克风初始化失败: {e}")
            return False

    def _select_input_device(self) -> int:
        import pyaudio
        pa = self._pa
        preferred = os.getenv("AUDIO_INPUT_DEVICE_INDEX")
        if preferred is not None:
            return int(preferred)

        # 优先 USB 声卡
        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get('maxInputChannels', 0) > 0:
                name = info.get('name', '')
                if any(kw in name for kw in ('UAC', 'USB', 'hw:')):
                    return i

        # 回退默认
        try:
            return int(pa.get_default_input_device_info()['index'])
        except Exception:
            return 0

    def _get_device_name(self, idx: int) -> str:
        try:
            return self._pa.get_device_info_by_index(idx).get('name', '?')
        except Exception:
            return '?'

    def _probe_sample_rate(self, device_index: int) -> int:
        import pyaudio
        pa = self._pa
        for rate in [16000, 48000, 44100, 32000, 22050, 8000]:
            try:
                pa.is_format_supported(rate, input_device=device_index,
                                       input_channels=1, input_format=pyaudio.paInt16)
                return rate
            except Exception:
                continue
        info = pa.get_device_info_by_index(device_index)
        return int(info.get('defaultSampleRate', 48000))

    def _resample(self, audio: np.ndarray, orig_sr: int, target_sr: int) -> np.ndarray:
        if orig_sr == target_sr:
            return audio
        ratio = target_sr / orig_sr
        n_new = int(len(audio) * ratio)
        if n_new == 0:
            return np.array([], dtype=np.float32)
        indices = np.linspace(0, len(audio) - 1, n_new)
        return np.interp(indices, np.arange(len(audio)), audio).astype(np.float32)

    # ── VAD 检测 ────────────────────────────────────────

    def _detect_speech(self, audio: np.ndarray) -> bool:
        try:
            audio_int16 = (audio * 32767).astype(np.int16)
            if len(audio_int16) < self.vad_frame_size:
                audio_int16 = np.pad(audio_int16, (0, self.vad_frame_size - len(audio_int16)), 'constant')
            elif len(audio_int16) > self.vad_frame_size:
                audio_int16 = audio_int16[:self.vad_frame_size]
            return self._vad.is_speech(audio_int16.tobytes(), self.sample_rate)
        except Exception:
            return False

    # ── ASR 转写 ────────────────────────────────────────

    def _transcribe(self, segment: np.ndarray) -> Optional[str]:
        if self._asr_model is None:
            return None
        try:
            from funasr_onnx.utils.postprocess_utils import rich_transcription_postprocess
            # 归一化
            audio = segment.astype(np.float32)
            mx = np.max(np.abs(audio))
            if mx > 1e-6:
                audio = audio / mx * 0.95
            res = self._asr_model(audio, language="auto", use_itn=True)
            if res and len(res) > 0:
                text = rich_transcription_postprocess(res[0])
                return text.strip() if text else None
            return None
        except Exception as e:
            warn(f"ASR 推理异常: {e}")
            return None

    # ── 语音片段处理 ────────────────────────────────────

    def _process_segment(self):
        segment_started_ms = self._current_segment_started_ms or time.time() * 1000
        segment = np.concatenate(self._speech_chunks, axis=0).reshape(-1).astype(np.float32)
        self._speech_chunks = []
        self._current_segment_started_ms = None

        # 裁剪尾部静音（保留 200ms）
        tail_frames = int(0.2 * self.sample_rate / self.vad_frame_size)
        if self._silence_frames > tail_frames:
            cut = (self._silence_frames - tail_frames) * self.vad_frame_size
            if cut < len(segment):
                segment = segment[:-cut]

        speech_sec = len(segment) / float(self.sample_rate)
        if speech_sec < self.min_speech_duration:
            info(f"语音过短 ({speech_sec:.2f}s < {self.min_speech_duration}s)，跳过")
            return

        # ASR 转写
        t_asr = time.time()
        text = self._transcribe(segment)
        asr_ms = int((time.time() - t_asr) * 1000)
        vad_latency_ms = int(segment_started_ms - (t_asr - speech_sec - asr_ms / 1000) * 1000)
        total_ms = int((time.time() * 1000 - segment_started_ms))

        if not text:
            info(f"ASR 未识别到文本 (音频 {speech_sec:.2f}s, ASR {asr_ms}ms)")
            return

        # 唤醒词检测
        wake_hit, remainder = consume_wake_word(text, self.wake_word)

        turn = {
            "seq": len(self._turns) + 1,
            "text": text,
            "audio_sec": round(speech_sec, 2),
            "asr_ms": asr_ms,
            "vad_to_asr_ms": total_ms,
            "wake_hit": wake_hit,
            "remainder": remainder if wake_hit else "",
            "session_active": self._session_active,
        }
        self._turns.append(turn)
        self._print_turn(turn)

        if wake_hit:
            self._begin_session(text, total_ms, remainder)
        elif self._session_active:
            if remainder:
                self._pending_text = ""
                self._pending_since = 0
        else:
            info(f"未检测到唤醒词 \"{self.wake_word}\"")

    def _print_turn(self, turn: dict):
        seq = turn["seq"]
        text = turn["text"]
        audio_s = turn["audio_sec"]
        asr_ms = turn["asr_ms"]
        total_ms = turn["vad_to_asr_ms"]
        wake = turn["wake_hit"]
        session = turn["session_active"]

        state_label = ""
        if wake:
            state_label = f"{C_YELLOW}{C_BOLD}唤醒 {self.wake_word}{C_RESET}"
        elif session:
            state_label = f"{C_GREEN}会话中{C_RESET}"
        else:
            state_label = f"{C_DIM}待机{C_RESET}"

        print(f"\n  {C_MAGENTA}#{seq:02d}{C_RESET}  [{state_label}]")
        print(f"      识别文本: {C_BOLD}{C_CYAN}\"{text}\"{C_RESET}")
        print(f"      语音时长: {audio_s:.2f}s  |  ASR 耗时: {asr_ms}ms  |  VAD→ASR 总计: {total_ms}ms")
        if wake and turn.get("remainder"):
            print(f"      指令部分: {C_GREEN}\"{turn['remainder']}\"{C_RESET}")

    def _begin_session(self, wake_text: str, wake_latency_ms: int, remainder: str):
        self._session_active = True
        self._session_id = f"sess_{len(self._turns)}"
        self._session_started_at = time.time()
        self._session_deadline = self._session_started_at + self.session_window_seconds
        print(f"      {C_YELLOW}{C_BOLD}▸ 会话已激活 (窗口 {self.session_window_seconds}s){C_RESET}")
        if remainder:
            print(f"      {C_YELLOW}{C_BOLD}▸ 尾随指令: \"{remainder}\"{C_RESET}")

    def _end_session(self, reason: str):
        if not self._session_active:
            return
        duration = time.time() - self._session_started_at
        print(f"\n  {C_DIM}▸ 会话结束: {reason} (持续 {duration:.1f}s){C_RESET}")
        self._session_active = False
        self._session_id = None

    # ── 主循环 ──────────────────────────────────────────

    def run(self, duration_seconds: int = 60):
        """实时监听麦克风，VAD + ASR，直到超时或 Ctrl+C"""
        self._running = True
        deadline = time.time() + duration_seconds

        print(f"\n  {C_BOLD}{C_YELLOW}● 开始实时监听...{C_RESET}")
        print(f"  {C_DIM}说 \"{self.wake_word}\" 唤醒，然后说指令{C_RESET}")
        print(f"  {C_DIM}监听时长: {duration_seconds}s | 按 Ctrl+C 提前结束{C_RESET}")
        print()

        try:
            while self._running:
                if time.time() > deadline:
                    print(f"\n  {C_YELLOW}⏱ 监听时间到 ({duration_seconds}s){C_RESET}")
                    break

                # 会话超时
                if self._session_active and time.time() > self._session_deadline:
                    self._end_session("超时")

                # flush pending
                if self._pending_text and time.time() - self._pending_since >= self.endpoint_hold_seconds:
                    self._pending_text = ""
                    self._pending_since = 0

                try:
                    chunk = self._audio_q.get(timeout=0.05)
                    audio = chunk.reshape(-1)
                except queue.Empty:
                    continue

                # VAD
                is_speech = self._detect_speech(audio)

                if is_speech:
                    if not self._in_speech:
                        self._in_speech = True
                        # 把开口前 300ms 的历史音频拼入，防止吞掉字头
                        self._speech_chunks = list(self._pre_speech_buffer)
                        self._pre_speech_buffer.clear()
                        self._silence_frames = 0
                        self._speech_frames = 0
                        self._current_segment_started_ms = time.time() * 1000
                    self._speech_chunks.append(chunk)
                    self._silence_frames = 0
                    self._speech_frames += 1

                    # 超长截断
                    speech_sec = self._speech_frames * (self.vad_frame_size / self.sample_rate)
                    if speech_sec > self.max_speech_duration:
                        self._process_segment()
                        self._in_speech = False
                    continue

                # 非语音帧
                if not self._in_speech:
                    # 未说话时滚动保存最近 300ms 音频
                    self._pre_speech_buffer.append(chunk)
                    continue

                self._speech_chunks.append(chunk)
                self._silence_frames += 1
                self._speech_frames += 1

                silence_sec = self._silence_frames * (self.vad_frame_size / self.sample_rate)
                threshold = self.active_silence_threshold if self._session_active else self.silence_threshold

                if silence_sec >= threshold:
                    self._process_segment()
                    self._in_speech = False

        except KeyboardInterrupt:
            print(f"\n  {C_YELLOW}⏹ 用户中断{C_RESET}")

        self._end_session("停止")

    def cleanup(self):
        if self._stream:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
        if self._pa:
            try:
                self._pa.terminate()
            except Exception:
                pass

    # ── 统计报告 ────────────────────────────────────────

    def print_report(self):
        banner("测试结果统计")

        if not self._turns:
            warn("未捕获到任何语音片段")
            return

        n = len(self._turns)
        wake_hits = sum(1 for t in self._turns if t["wake_hit"])
        session_turns = sum(1 for t in self._turns if t["session_active"] and not t["wake_hit"])
        idle_turns = sum(1 for t in self._turns if not t["session_active"] and not t["wake_hit"])

        asr_latencies = [t["asr_ms"] for t in self._turns]
        total_latencies = [t["vad_to_asr_ms"] for t in self._turns]
        audio_durations = [t["audio_sec"] for t in self._turns]

        print(f"  {C_BOLD}语音片段总数:{C_RESET}   {n}")
        print(f"  {C_BOLD}唤醒词命中:{C_RESET}     {C_GREEN}{wake_hits}{C_RESET} 次")
        print(f"  {C_BOLD}会话内指令:{C_RESET}     {session_turns} 次")
        print(f"  {C_BOLD}待机期语音:{C_RESET}     {idle_turns} 次 (未触发唤醒)")
        print()

        print(f"  {C_BOLD}── ASR 转写延迟 ──{C_RESET}")
        print(f"  平均: {sum(asr_latencies)/len(asr_latencies):.0f} ms  "
              f"| 最小: {min(asr_latencies)} ms  "
              f"| 最大: {max(asr_latencies)} ms")
        print()

        print(f"  {C_BOLD}── VAD→ASR 全链路延迟 ──{C_RESET}")
        print(f"  平均: {sum(total_latencies)/len(total_latencies):.0f} ms  "
              f"| 最小: {min(total_latencies)} ms  "
              f"| 最大: {max(total_latencies)} ms")
        print()

        print(f"  {C_BOLD}── 语音片段时长 ──{C_RESET}")
        print(f"  平均: {sum(audio_durations)/len(audio_durations):.2f}s  "
              f"| 最短: {min(audio_durations):.2f}s  "
              f"| 最长: {max(audio_durations):.2f}s")
        print()

        print(f"  {C_BOLD}── 逐条详情 ──{C_RESET}")
        print(f"  {'#':>3}  {'状态':<6}  {'识别文本':<30}  {'语音':>6}  {'ASR':>6}  {'总计':>6}")
        print(f"  {'─' * 3}  {'─' * 6}  {'─' * 30}  {'─' * 6}  {'─' * 6}  {'─' * 6}")
        for t in self._turns:
            if t["wake_hit"]:
                state = f"{C_YELLOW}唤醒{C_RESET}"
            elif t["session_active"]:
                state = f"{C_GREEN}会话{C_RESET}"
            else:
                state = f"{C_DIM}待机{C_RESET}"
            text_disp = t["text"][:28] + ".." if len(t["text"]) > 30 else t["text"]
            print(f"  {t['seq']:>3}  {state:<14}  {text_disp:<30}  "
                  f"{t['audio_sec']:>5.1f}s  {t['asr_ms']:>4d}ms  {t['vad_to_asr_ms']:>4d}ms")

        # 唤醒词配置
        print(f"\n  {C_DIM}唤醒词: \"{self.wake_word}\" | VAD aggressiveness: {self.vad_aggressiveness} "
              f"| 静音阈值: {self.silence_threshold}s{C_RESET}")


# ── Main ────────────────────────────────────────────────────
def main():
    duration = 60
    if len(sys.argv) > 1:
        try:
            duration = int(sys.argv[1])
        except ValueError:
            pass

    print(f"\n{C_BOLD}{'═' * 64}{C_RESET}")
    print(f"{C_BOLD}  兴享智家 — ASR 模块实时麦克风测试{C_RESET}")
    print(f"{C_BOLD}{'═' * 64}{C_RESET}")

    tester = MicASRTester()

    # 1. VAD
    banner("1. WebRTC VAD 初始化")
    if not tester.init_vad():
        print("\n{C_RED}VAD 初始化失败，退出{C_RESET}")
        return

    # 2. ASR 模型
    if not tester.init_asr():
        print(f"\n{C_RED}ASR 模型加载失败，退出{C_RESET}")
        return

    # 3. 麦克风
    if not tester.init_mic():
        print(f"\n{C_RED}麦克风初始化失败，退出{C_RESET}")
        return

    # 4. 实时监听
    banner("2. 实时监听 (麦克风 → VAD → ASR)")
    print(f"  唤醒词:    {C_BOLD}{C_YELLOW}{tester.wake_word}{C_RESET}")
    print(f"  静音阈值:  {tester.silence_threshold}s (会话内 {tester.active_silence_threshold}s)")
    print(f"  最短语音:  {tester.min_speech_duration}s")
    print(f"  会话窗口:  {tester.session_window_seconds}s")

    try:
        tester.run(duration_seconds=duration)
    finally:
        tester.cleanup()

    # 5. 统计
    tester.print_report()

    print(f"\n{C_DIM}Python: {sys.version.split()[0]}  |  Conda env: ZTC{C_RESET}")
    print(f"{C_DIM}Project: {PROJECT_ROOT}{C_RESET}\n")


if __name__ == "__main__":
    main()
