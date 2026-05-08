from __future__ import annotations

import base64
import gc
import hashlib
import io
import json
import os
import queue
import re
import resource
import threading
import time
import urllib.error
import urllib.request
import uuid
import wave
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Deque, Dict, List, Optional, Sequence, Tuple

import cv2
import numpy as np
import yaml
from fastapi import FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.agent.knowledge_base import KnowledgeBaseManager
from app.asr import ASRModule
from app.asr.microphone_runtime import MicrophoneWakeListener
from app.family import FamilyAssistantService
from app.intent import BgeOnnxEmbedder, IntentModule, classify_intent, extract_slots
from app.llm import LLMAgent
from app.mask import MaskModule
from app.runtime.bootstrap import bootstrap_runtime
from app.runtime.reminders import ReminderScheduler
from app.tts import TTSModule
from app.voice import VoiceAgentPipeline
from app.vision.camera_source import open_camera_capture, parse_camera_source
from app.vision.fall_detection import FallDetector, FrameAnalysis, analyze_video_file
from app.vision.medication_detection import MedicationActionDetector, MedicationAnalysis

bootstrap_runtime()

def _ensure_tts_provider() -> None:
    configured = os.getenv("SHERPA_TTS_PROVIDER", "").strip().lower()
    try:
        import onnxruntime as ort

        providers = set(ort.get_available_providers())
    except Exception:
        providers = set()
    has_gpu = bool({"CUDAExecutionProvider", "TensorrtExecutionProvider"} & providers)
    if has_gpu:
        if not configured:
            os.environ["SHERPA_TTS_PROVIDER"] = "cuda"
        return
    os.environ["SHERPA_TTS_PROVIDER"] = "cpu"


_ensure_tts_provider()
DEFAULT_ELDERLY_USER_ID = int(os.getenv("FAMILY_DEFAULT_ELDERLY_USER_ID", os.getenv("AGENT_USER_ID", "1")) or "1")
DEFAULT_FAMILY_USER_ID = int(os.getenv("FAMILY_DEFAULT_USER_ID", "2") or "2")


@dataclass(frozen=True)
class ModelSpec:
    model_id: str
    task: str
    backend: str
    path: str
    dim: Optional[int]
    normalize: bool
    labels: Tuple[str, ...]


class EmbeddingRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    text: Optional[str] = None
    texts: Optional[List[str]] = None


class IntentRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    text: str = Field(..., min_length=1)


class AsrSource(BaseModel):
    type: str = Field(..., min_length=1, description="audio_file")
    path: str = Field(..., min_length=1)


class AsrTranscribeRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    source: AsrSource
    sample_rate: int = Field(default=16000, ge=8000, le=48000)


class RuntimeSpeechRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)
    session_id: Optional[int] = Field(default=None, ge=1)


class RuntimeWakeTextRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


class RuntimeFallInjectRequest(BaseModel):
    confidence: float = Field(default=0.95, ge=0.0, le=1.0)
    location: str = Field(default="living_room", min_length=1, max_length=120)


class FamilyChatRequest(BaseModel):
    family_user_id: int = Field(default=DEFAULT_FAMILY_USER_ID, ge=1)
    elderly_user_id: int = Field(default=DEFAULT_ELDERLY_USER_ID, ge=1)
    message: str = Field(..., min_length=1, max_length=1000)


class FamilyBroadcastRequest(BaseModel):
    family_user_id: int = Field(default=DEFAULT_FAMILY_USER_ID, ge=1)
    elderly_user_id: int = Field(default=DEFAULT_ELDERLY_USER_ID, ge=1)
    text: str = Field(..., min_length=1, max_length=1000)


class KnowledgeImportRequest(BaseModel):
    path: Optional[str] = Field(default=None, min_length=1)
    title: Optional[str] = Field(default=None, min_length=1)
    text: Optional[str] = None
    namespace: str = Field(default="public_kb", min_length=1, max_length=80)
    privacy_level: str = Field(default="public", min_length=1, max_length=40)
    chunk_size: int = Field(default=360, ge=120, le=2000)
    chunk_overlap: int = Field(default=60, ge=0, le=400)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class FallDetectSource(BaseModel):
    type: str = Field(..., min_length=1, description="video_file")
    path: str = Field(..., min_length=1)


class FallDetectRequest(BaseModel):
    model_id: str = Field(..., min_length=1)
    source: FallDetectSource
    max_frames: int = Field(default=1200, ge=1, le=20000)


PROJECT_ROOT = Path(__file__).resolve().parents[3]
MODELS_YAML = os.getenv(
    "MODELS_YAML",
    str(
        (PROJECT_ROOT / "configs" / "models.yaml")
        if (PROJECT_ROOT / "configs" / "models.yaml").exists()
        else Path("/app/configs/models.yaml")
    ),
)


def _load_model_specs(models_yaml_path: str) -> Dict[str, ModelSpec]:
    if not os.path.exists(models_yaml_path):
        return {}
    with open(models_yaml_path, "r", encoding="utf-8") as f:
        raw = yaml.safe_load(f) or {}
    items = raw.get("models") or []
    specs: Dict[str, ModelSpec] = {}
    for item in items:
        model_id = str(item.get("id") or "").strip()
        if not model_id:
            continue
        specs[model_id] = ModelSpec(
            model_id=model_id,
            task=str(item.get("task") or "").strip(),
            backend=str(item.get("backend") or "").strip(),
            path=str(item.get("path") or "").strip(),
            dim=(int(item.get("dim")) if item.get("dim") is not None else None),
            normalize=bool(item.get("normalize") or False),
            labels=tuple(item.get("labels") or []),
        )
    return specs


def _hash_embedding(text: str, dim: int, normalize: bool) -> List[float]:
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    seed = int.from_bytes(digest[:8], byteorder="little", signed=False)
    rng = np.random.default_rng(seed)
    vec = rng.standard_normal(dim, dtype=np.float32)
    if normalize:
        n = float(np.linalg.norm(vec) + 1e-12)
        vec = vec / n
    return vec.astype(np.float32).tolist()


def _process_rss_mb() -> float:
    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024.0


def _trim_process_memory() -> None:
    gc.collect()
    try:
        import ctypes

        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except Exception:
        pass


def _parse_iso_datetime(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace(" ", "T")
    try:
        return datetime.fromisoformat(normalized)
    except Exception:
        return None


class RuntimeEventHub:
    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._events: Deque[Dict[str, Any]] = deque(maxlen=800)
        self._subscribers: set[queue.Queue] = set()
        self._event_id = 0

        self._running = True
        self._last_error: Optional[str] = None
        self._boot = {"audio_mode": "microphone", "video_mode": "camera"}
        self._devices = {
            "microphone": {"available": True, "detail": "system microphone (PyAudio/ALSA)"},
            "camera": {"available": True, "detail": "opencv capture"},
        }
        self._voice_state = {"state": "idle", "note": "等待唤醒词“小智”"}
        self._voice_diagnostics: Dict[str, Any] = {}
        self._turn_summary: Dict[str, Any] = {}

    def set_device(self, name: str, *, available: bool, detail: str) -> None:
        with self._lock:
            self._devices[str(name)] = {"available": bool(available), "detail": str(detail or "")}

    def set_boot(self, **payload: Any) -> None:
        with self._lock:
            for key, value in payload.items():
                self._boot[str(key)] = value

    def publish(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        with self._lock:
            payload_type = str((payload or {}).get("type") or "")
            payload_data = dict((payload or {}).get("data") or {})
            if payload_type == "voice_state":
                self._voice_state = payload_data
            elif payload_type == "voice_diagnostics":
                self._voice_diagnostics = payload_data
            elif payload_type == "turn_summary":
                self._turn_summary = payload_data

            self._event_id += 1
            envelope = {"id": self._event_id, "payload": payload}
            self._events.append(envelope)

            dead: List[queue.Queue] = []
            for subscriber in list(self._subscribers):
                try:
                    subscriber.put_nowait(envelope)
                except Exception:
                    dead.append(subscriber)
            for subscriber in dead:
                self._subscribers.discard(subscriber)
            return envelope

    def poll(self, since: int = 0, limit: int = 100) -> Dict[str, Any]:
        with self._lock:
            events = [item for item in self._events if int(item.get("id", 0)) > since]
            if len(events) > limit:
                events = events[-limit:]
            last_event_id = int(events[-1]["id"]) if events else since
            return {"events": events, "last_event_id": last_event_id}

    def status(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "running": self._running,
                "boot": dict(self._boot),
                "devices": json.loads(json.dumps(self._devices, ensure_ascii=False)),
                "voice": {
                    "state": dict(self._voice_state),
                    "diagnostics": dict(self._voice_diagnostics),
                    "turn_summary": dict(self._turn_summary),
                },
                "events": {
                    "buffer_size": len(self._events),
                    "last_event_id": self._event_id,
                    "subscriber_count": len(self._subscribers),
                },
                "last_error": self._last_error,
            }

    def set_error(self, error: Optional[str]) -> None:
        with self._lock:
            self._last_error = error

    def event_stream_response(self) -> StreamingResponse:
        def _generator():
            subscriber: queue.Queue = queue.Queue(maxsize=256)
            with self._lock:
                self._subscribers.add(subscriber)
            try:
                while True:
                    try:
                        envelope = subscriber.get(timeout=15.0)
                    except queue.Empty:
                        yield ": keepalive\n\n"
                        continue
                    yield f"data: {json.dumps(envelope, ensure_ascii=False)}\n\n"
            finally:
                with self._lock:
                    self._subscribers.discard(subscriber)

        return StreamingResponse(
            _generator(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )


@dataclass
class MedicationFollowUpTask:
    reminder_id: int
    title: str
    message: str
    session_id: Optional[int]
    due_at: str
    reminder: Dict[str, Any]
    started_ts: float
    expires_ts: float
    positive_hits: int = 0
    last_score: float = 0.0
    last_publish_ts: float = 0.0
    finalized: bool = False


class RuntimeOrchestrator:
    def __init__(self, pipeline: VoiceAgentPipeline, hub: RuntimeEventHub) -> None:
        self.pipeline = pipeline
        self.hub = hub
        self.wake_word = os.getenv("RUNTIME_WAKE_WORD", "小智").strip() or "小智"
        self._active_session_id: Optional[int] = None
        self._fall_lock = threading.RLock()
        self._fall_event_cooldown_s = float(os.getenv("FALL_ALERT_COOLDOWN_S", "20") or "20")
        self._fall_default_location = os.getenv("FALL_ALERT_LOCATION", "living_room").strip() or "living_room"
        self._last_fall_alert_ts = 0.0
        self._medication_followups: Dict[int, MedicationFollowUpTask] = {}
        self._medication_lock = threading.RLock()
        self._medication_window_s = float(os.getenv("MEDICATION_FOLLOWUP_WINDOW_S", "300") or "300")
        self._medication_score_threshold = float(os.getenv("MEDICATION_FOLLOWUP_SCORE", "0.48") or "0.48")
        self._medication_progress_interval_s = float(os.getenv("MEDICATION_PROGRESS_INTERVAL_S", "8") or "8")
        self._medication_stop = threading.Event()
        self._medication_thread: Optional[threading.Thread] = None
        self.reminder_scheduler = ReminderScheduler(
            bridge=self.pipeline.agent.tool_proxy.bridge,
            publish_event=self._publish_runtime_event,
            synthesize_tts=self._synthesize_runtime_tts,
            ensure_session_id=self._ensure_runtime_session_id,
        )
        self.microphone_listener = MicrophoneWakeListener(
            asr_module=self.pipeline.asr,
            on_wake_text=self._handle_microphone_text,
            wake_word=self.wake_word,
        )

    def start(self) -> None:
        self.reminder_scheduler.start()
        self._start_medication_loop()
        self.microphone_listener.start()
        mic_status = self.microphone_listener.status()
        self.hub.set_device(
            "microphone",
            available=bool(mic_status.get("available")),
            detail=str(mic_status.get("error") or mic_status.get("detail") or ""),
        )
        self.hub.set_boot(audio_mode="microphone" if mic_status.get("available") else "degraded")

    def stop(self) -> None:
        self.reminder_scheduler.stop()
        self._stop_medication_loop()
        self.microphone_listener.stop()

    def _emit_voice_state(self, state: str, note: str, **extra: Any) -> None:
        self.hub.publish({"type": "voice_state", "data": {"state": state, "note": note, **extra}})

    def _emit_diag(self, **payload: Any) -> None:
        self.hub.publish({"type": "voice_diagnostics", "data": payload})

    def _start_medication_loop(self) -> None:
        with self._medication_lock:
            if self._medication_thread is not None and self._medication_thread.is_alive():
                return
            self._medication_stop.clear()
            self._medication_thread = threading.Thread(
                target=self._medication_followup_loop,
                name="runtime-medication-followup",
                daemon=True,
            )
            self._medication_thread.start()

    def _stop_medication_loop(self) -> None:
        self._medication_stop.set()
        thread = self._medication_thread
        if thread is not None:
            thread.join(timeout=2.0)
        with self._medication_lock:
            self._medication_thread = None

    def _medication_followup_loop(self) -> None:
        while not self._medication_stop.is_set():
            self._check_medication_followup_timeouts()
            self._medication_stop.wait(1.5)

    def _publish_runtime_event(self, payload: Dict[str, Any]) -> Dict[str, Any]:
        envelope = self.hub.publish(payload)
        event_type = str((payload or {}).get("type") or "")
        data = dict((payload or {}).get("data") or {})
        if event_type == "care_reminder" and data.get("action") == "eat_medicine":
            self._start_medication_followup(data)
        return envelope

    def _coerce_wake_text(self, text: str) -> str:
        cleaned = str(text or "").strip()
        compact = re.sub(r"\s+", "", cleaned)
        match = re.search(r"(小智|小志|小知|小枝)", compact)
        if not match:
            raise RuntimeError(f"wake text must contain wake word: {self.wake_word}")
        remainder = compact[match.end() :].lstrip("，,。！？!?:：、 ")
        return remainder

    def _handle_microphone_text(self, text: str) -> None:
        try:
            self.handle_text(text, require_wake=True)
        except Exception as exc:
            self.hub.publish(
                {
                    "type": "voice_diagnostics",
                    "data": {
                        "route": "microphone",
                        "error": f"microphone wake handling failed: {exc}",
                    },
                }
            )

    def _synthesize_runtime_tts(self, text: str) -> Optional[bytes]:
        if not text or not self.pipeline.tts.available():
            return None
        return self.pipeline.tts.synthesize(text)

    def _ensure_runtime_session_id(self) -> Optional[int]:
        if self._active_session_id is not None:
            return self._active_session_id
        bridge = self.pipeline.agent.tool_proxy.bridge
        try:
            session_id = bridge.ensure_session()
        except Exception:
            session_id = None
        if session_id is not None:
            self._active_session_id = int(session_id)
        return self._active_session_id

    def _persist_runtime_conversation(self, user_text: str, assistant_text: str) -> None:
        session_id = self._ensure_runtime_session_id()
        if session_id is None:
            return
        bridge = self.pipeline.agent.tool_proxy.bridge
        try:
            bridge.create_message("user", user_text, session_id=session_id)
        except Exception:
            pass
        try:
            bridge.create_message("assistant", assistant_text, session_id=session_id)
        except Exception:
            pass

    def _bridge_for_user(self, user_id: int):
        base_bridge = self.pipeline.agent.tool_proxy.bridge
        return type(base_bridge)(
            type(base_bridge.config)(
                base_url=base_bridge.config.base_url,
                user_id=int(user_id),
                session_id=None,
                source=base_bridge.config.source,
                timeout_s=base_bridge.config.timeout_s,
                auto_create_session=base_bridge.config.auto_create_session,
            )
        )

    @staticmethod
    def _latest_session_id(sessions: Sequence[Dict[str, Any]]) -> Optional[int]:
        best_id: Optional[int] = None
        best_dt: Optional[datetime] = None
        for item in sessions:
            session_id = int(item.get("id") or item.get("sessionId") or 0)
            if session_id <= 0:
                continue
            candidate_dt = (
                _parse_iso_datetime(item.get("endedAt") or item.get("ended_at"))
                or _parse_iso_datetime(item.get("startedAt") or item.get("started_at"))
                or datetime.min
            )
            if best_id is None or candidate_dt > (best_dt or datetime.min):
                best_id = session_id
                best_dt = candidate_dt
        return best_id

    def sync_tool_side_effects(self, tool_name: str, response: Dict[str, Any]) -> None:
        if str(response.get("status") or "").lower() != "succeeded":
            return
        result = dict(response.get("result") or {})
        if tool_name == "set_reminder":
            try:
                self.reminder_scheduler.ingest_reminder(result)
            except Exception:
                pass
            return
        if tool_name == "cancel_reminder":
            try:
                self.handle_removed_reminders(list(result.get("removed") or []), reason="cancelled")
            except Exception:
                pass

    def broadcast_family_message(
        self,
        *,
        text: str,
        family_user_id: int,
        family_user_name: str,
        elderly_user_id: int,
    ) -> Dict[str, Any]:
        message_text = str(text or "").strip()
        if not message_text:
            raise RuntimeError("family broadcast text is empty")

        family_name = str(family_user_name or f"家属{family_user_id}").strip() or f"家属{family_user_id}"
        elderly_bridge = self._bridge_for_user(elderly_user_id)
        try:
            elderly_user = elderly_bridge.get_user(elderly_user_id) or {}
        except Exception:
            elderly_user = {}
        elderly_name = str(elderly_user.get("username") or f"老人{elderly_user_id}").strip() or f"老人{elderly_user_id}"

        session_id: Optional[int] = None
        try:
            session_id = self._latest_session_id(elderly_bridge.list_sessions(user_id=elderly_user_id))
        except Exception:
            session_id = None
        if session_id is None:
            try:
                session_id = elderly_bridge.ensure_session()
            except Exception:
                session_id = None

        stored_text = f"【家属转达】{family_name}：{message_text}"
        spoken_text = f"{family_name}给您捎来一句话：{message_text}"
        if session_id is not None:
            try:
                elderly_bridge.create_message("assistant", stored_text, session_id=session_id)
            except Exception:
                pass

        audio_b64 = None
        audio = self._synthesize_runtime_tts(spoken_text)
        if audio:
            audio_b64 = base64.b64encode(audio).decode("ascii")

        payload = {
            "ok": True,
            "family_user_id": int(family_user_id),
            "family_user_name": family_name,
            "elderly_user_id": int(elderly_user_id),
            "elderly_name": elderly_name,
            "session_id": session_id,
            "display_text": f"家属转达：{message_text}",
            "stored_text": stored_text,
            "spoken_text": spoken_text,
            "message": f"我已经替您把这句话转达给 {elderly_name}：{message_text}。老人端现在会收到对话记录，并进行本地播报。",
            "audio_b64": audio_b64,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.hub.publish({"type": "family_broadcast", "data": payload})
        return payload

    def serves_user(self, user_id: int) -> bool:
        return int(user_id) == int(self.pipeline.agent.tool_proxy.bridge.config.user_id)

    def _start_medication_followup(self, reminder_event: Dict[str, Any]) -> None:
        reminder_id = int(reminder_event.get("reminder_id") or 0)
        if reminder_id <= 0:
            return
        now = time.time()
        task = MedicationFollowUpTask(
            reminder_id=reminder_id,
            title=str(reminder_event.get("title") or ((reminder_event.get("reminder") or {}).get("task")) or "服药提醒").strip(),
            message=str(reminder_event.get("message") or "").strip(),
            session_id=reminder_event.get("session_id"),
            due_at=str(reminder_event.get("due_at") or "").strip(),
            reminder=dict(reminder_event.get("reminder") or {}),
            started_ts=now,
            expires_ts=now + max(60.0, self._medication_window_s),
        )
        with self._medication_lock:
            self._medication_followups[reminder_id] = task
        self.hub.publish(
            {
                "type": "medication_followup",
                "data": {
                    "status": "watching",
                    "reminder_id": reminder_id,
                    "title": task.title,
                    "message": "服药提醒已触发，后台正在持续关注摄像头中的吃药动作。",
                    "confidence": 0.0,
                    "session_id": task.session_id,
                    "due_at": task.due_at,
                    "reminder": task.reminder,
                },
            }
        )

    def _forget_medication_followups(self, reminder_ids: Sequence[int]) -> None:
        ids = {int(item) for item in reminder_ids if int(item) > 0}
        if not ids:
            return
        with self._medication_lock:
            for reminder_id in ids:
                self._medication_followups.pop(reminder_id, None)

    def _publish_removed_reminders(self, removed: Sequence[Dict[str, Any]], *, reason: str) -> None:
        for item in removed:
            reminder_id = int(item.get("reminderId") or item.get("reminder_id") or 0)
            if reminder_id <= 0:
                continue
            self.hub.publish(
                {
                    "type": "reminder_removed",
                    "data": {
                        "reminder_id": reminder_id,
                        "title": item.get("task") or item.get("title") or "提醒",
                        "due_at": item.get("reminderTime") or item.get("due_at") or "",
                        "reason": reason,
                        "message": (
                            "这条提醒我已经帮您取消了。"
                            if reason == "cancelled"
                            else "这条提醒已经完成，我先帮您从提醒列表里收起来了。"
                        ),
                    },
                }
            )

    def handle_removed_reminders(self, removed: Sequence[Dict[str, Any]], *, reason: str) -> None:
        ids = [
            int(item.get("reminderId") or item.get("reminder_id") or 0)
            for item in removed
            if int(item.get("reminderId") or item.get("reminder_id") or 0) > 0
        ]
        if not ids:
            return
        self.reminder_scheduler.forget_reminders(ids)
        self._forget_medication_followups(ids)
        self._publish_removed_reminders(list(removed), reason=reason)

    def cancel_reminder(self, reminder_id: int) -> Dict[str, Any]:
        response = self.pipeline.agent.tool_proxy.execute("cancel_reminder", {"reminderId": int(reminder_id)})
        if response.get("status") == "succeeded":
            removed = list((response.get("result") or {}).get("removed") or [])
            self.handle_removed_reminders(removed, reason="cancelled")
        return response

    def handle_fall_observation(
        self,
        analysis: FrameAnalysis,
        *,
        location: Optional[str] = None,
        source: str = "yolo_pose_camera",
    ) -> None:
        if not bool(getattr(analysis, "is_fall", False)):
            return
        observed_ts = float(getattr(analysis, "timestamp", time.time()) or time.time())
        confidence = round(float(getattr(analysis, "fall_score", 0.0) or 0.0), 4)
        with self._fall_lock:
            if observed_ts - self._last_fall_alert_ts < self._fall_event_cooldown_s:
                return
            self._last_fall_alert_ts = observed_ts

        resolved_location = str(location or self._fall_default_location).strip() or self._fall_default_location
        payload = {
            "type": "emergency_alert",
            "data": {
                "type": "emergency_alert",
                "priority": "critical",
                "message": "检测到老人疑似摔倒，正在启动紧急提醒。",
                "actions": ["记录风险事件", "前端弹窗告警", "准备联系家属"],
                "location": resolved_location,
                "source": source,
                "confidence": confidence,
                "countdown_seconds": 10,
            },
        }
        self.hub.publish(payload)

        try:
            bridge = self.pipeline.agent.tool_proxy.bridge
            bridge.send_fall_event(
                score=confidence,
                event_id=f"fall_{int(observed_ts * 1000)}_{uuid.uuid4().hex[:6]}",
                payload={
                    "location": resolved_location,
                    "source": source,
                    "confidence": confidence,
                },
            )
        except Exception:
            pass

    def _check_medication_followup_timeouts(self) -> None:
        now = time.time()
        timed_out: List[MedicationFollowUpTask] = []
        with self._medication_lock:
            for reminder_id, task in list(self._medication_followups.items()):
                if task.finalized:
                    self._medication_followups.pop(reminder_id, None)
                    continue
                if now >= task.expires_ts:
                    task.finalized = True
                    timed_out.append(task)
                    self._medication_followups.pop(reminder_id, None)
        for task in timed_out:
            self.hub.publish(
                {
                    "type": "medication_followup",
                    "data": {
                        "status": "missed",
                        "reminder_id": task.reminder_id,
                        "title": task.title,
                        "message": f"刚才提醒您的“{task.title}”，我还没有在画面里看到比较明确的服药动作。如果您已经吃好了就不用担心；如果还没吃，记得抽空尽快服用。",
                        "confidence": round(float(task.last_score), 3),
                        "session_id": task.session_id,
                        "due_at": task.due_at,
                        "reminder": task.reminder,
                    },
                }
            )
            if str((task.reminder or {}).get("frequency") or "once").strip().lower() in {"once", ""}:
                try:
                    self.pipeline.agent.tool_proxy.bridge.delete_reminder(task.reminder_id)
                except Exception:
                    pass
                self._publish_removed_reminders(
                    [
                        {
                            "reminderId": task.reminder_id,
                            "task": task.title,
                            "reminderTime": task.due_at,
                        }
                    ],
                    reason="completed",
                )

    def handle_medication_observation(self, analysis: MedicationAnalysis) -> None:
        now = float(getattr(analysis, "timestamp", time.time()) or time.time())
        detected_task: Optional[MedicationFollowUpTask] = None
        progress_updates: List[MedicationFollowUpTask] = []

        with self._medication_lock:
            active_tasks = sorted(
                (task for task in self._medication_followups.values() if not task.finalized),
                key=lambda item: item.started_ts,
            )
            for task in active_tasks:
                task.last_score = max(task.last_score, float(analysis.medicine_score))

            if active_tasks:
                primary = next((task for task in active_tasks if not task.finalized), None)
                if primary is not None:
                    is_confident = bool(
                        analysis.triggered_event
                        or (analysis.is_taking_medicine and analysis.medicine_score >= self._medication_score_threshold)
                    )
                    if is_confident:
                        primary.positive_hits += 1
                    else:
                        primary.positive_hits = max(0, primary.positive_hits - 1)

                    if (
                        analysis.triggered_event
                        or (
                            analysis.is_taking_medicine
                            and analysis.medicine_score >= self._medication_score_threshold
                            and primary.positive_hits >= 2
                        )
                    ):
                        primary.finalized = True
                        detected_task = primary
                    elif (
                        analysis.is_taking_medicine
                        and analysis.medicine_score >= self._medication_score_threshold * 0.80
                        and now - primary.last_publish_ts >= self._medication_progress_interval_s
                    ):
                        primary.last_publish_ts = now
                        progress_updates.append(primary)

            if detected_task is not None:
                self._medication_followups.pop(detected_task.reminder_id, None)

        for task in progress_updates:
            self.hub.publish(
                {
                    "type": "medication_followup",
                    "data": {
                        "status": "watching",
                        "reminder_id": task.reminder_id,
                        "title": task.title,
                        "message": "后台仍在关注摄像头中的吃药动作。",
                        "confidence": round(float(analysis.medicine_score), 3),
                        "session_id": task.session_id,
                        "due_at": task.due_at,
                        "reminder": task.reminder,
                    },
                }
            )

        if detected_task is not None:
            confirm_text = f"我看到您像是已经把“{detected_task.title}”服用了，这条提醒我先帮您结束啦。"
            audio_b64 = None
            audio = self._synthesize_runtime_tts(confirm_text)
            if audio:
                audio_b64 = base64.b64encode(audio).decode("ascii")
            if detected_task.session_id:
                try:
                    self.pipeline.agent.tool_proxy.bridge.create_message(
                        "assistant",
                        confirm_text,
                        session_id=detected_task.session_id,
                    )
                except Exception:
                    pass
            self.hub.publish(
                {
                    "type": "medication_followup",
                    "data": {
                        "status": "detected",
                        "reminder_id": detected_task.reminder_id,
                        "title": detected_task.title,
                        "message": confirm_text,
                        "confidence": round(float(analysis.medicine_score), 3),
                        "session_id": detected_task.session_id,
                        "due_at": detected_task.due_at,
                        "reminder": detected_task.reminder,
                        "audio_b64": audio_b64,
                    },
                }
            )
            if str((detected_task.reminder or {}).get("frequency") or "once").strip().lower() in {"once", ""}:
                try:
                    self.pipeline.agent.tool_proxy.bridge.delete_reminder(detected_task.reminder_id)
                except Exception:
                    pass
                self._publish_removed_reminders(
                    [
                        {
                            "reminderId": detected_task.reminder_id,
                            "task": detected_task.title,
                            "reminderTime": detected_task.due_at,
                        }
                    ],
                    reason="completed",
                )

    def _publish_turn(
        self,
        *,
        turn_id: str,
        user_input: str,
        response_text: str,
        tts_audio_bytes: Optional[bytes],
        tool_used: str,
        fine_intent: str,
        slots: Dict[str, Any],
        asr_latency_ms: int,
        intent_latency_ms: float,
        llm_latency_ms: float,
        tool_latency_ms: float,
        tts_latency_ms: float,
        route_label: str,
        turn_started: float,
        agent_trace: Optional[Dict[str, Any]] = None,
        masked_text: str = "",
        mask_map: Optional[Dict[str, Dict[str, str]]] = None,
    ) -> None:
        audio_b64 = base64.b64encode(tts_audio_bytes).decode("ascii") if tts_audio_bytes else None
        trace_data = dict(agent_trace or {})
        plan = dict(trace_data.get("plan") or {})
        mask_items = dict(mask_map or {})
        mask_aliases = sorted(mask_items.keys())
        mask_count = len(mask_aliases)

        self.hub.publish(
            {
                "type": "intent_decision",
                "data": {
                    "turn_id": turn_id,
                    "intent": fine_intent,
                    "slots": slots,
                    "route": route_label,
                    "asr_latency_ms": asr_latency_ms,
                    "intent_latency_ms": round(intent_latency_ms, 2),
                },
            }
        )

        self._emit_diag(
            turn_id=turn_id,
            asr_final_text=user_input,
            intent=fine_intent,
            slots=slots,
            route=route_label,
            masked_text=masked_text,
            mask_count=mask_count,
            mask_aliases=mask_aliases,
            agent_trace=trace_data,
        )

        self.hub.publish(
            {
                "type": "conversation",
                "data": {
                    "turn_id": turn_id,
                    "user_input": user_input,
                    "response": response_text,
                    "tool_used": tool_used,
                    "audio_b64": audio_b64,
                    "agent_trace": trace_data,
                    "tool_results": list(trace_data.get("tool_results") or []),
                },
            }
        )

        summary = {
            "turn_id": turn_id,
            "route": route_label,
            "asr_latency_ms": asr_latency_ms,
            "intent_latency_ms": round(intent_latency_ms, 2),
            "llm_latency_ms": round(llm_latency_ms, 2),
            "tool_latency_ms": round(tool_latency_ms, 2),
            "tts_latency_ms": round(tts_latency_ms, 2),
            "end_to_end_latency_ms": round((time.perf_counter() - turn_started) * 1000.0, 2),
            "mask_count": mask_count,
            "masked_text": masked_text,
            "agent_mode": plan.get("mode") or "",
            "agent_tool_name": plan.get("tool_name"),
            "used_cloud": bool(trace_data.get("used_cloud")),
            "used_rag": bool(trace_data.get("used_rag")),
            "used_tool": bool(trace_data.get("used_tool")),
            "agent_trace": trace_data,
        }
        self.hub.publish({"type": "turn_summary", "data": summary})

    def handle_text(self, text: str, *, require_wake: bool, session_id: Optional[int] = None) -> Dict[str, Any]:
        incoming = str(text or "").strip()
        if not incoming:
            raise RuntimeError("wake text is empty")
        if session_id is not None:
            self._active_session_id = session_id

        utterance = self._coerce_wake_text(incoming) if require_wake else incoming
        if not utterance:
            utterance = "你好"

        turn_id = f"turn_{uuid.uuid4().hex[:10]}"
        turn_started = time.perf_counter()

        self._emit_voice_state("listening", "已唤醒，正在听您说话。", wake_word=self.wake_word)
        self.hub.publish(
            {
                "type": "speech_final",
                "data": {
                    "text": utterance,
                    "full_text": incoming,
                    "turn_id": turn_id,
                    "session_id": "synthetic_wake",
                    "asr_latency_ms": 0,
                },
            }
        )

        self._emit_voice_state("understanding", "正在理解您的意图。")

        fine_intent_started = time.perf_counter()
        fine_intent, _ = classify_intent(utterance)
        slots = extract_slots(utterance, fine_intent)
        fine_intent_ms = (time.perf_counter() - fine_intent_started) * 1000.0

        tool_used = ""
        llm_latency_ms = 0.0
        tool_latency_ms = 0.0
        tts_latency_ms = 0.0

        self._emit_voice_state("responding", "正在生成回复。")
        pipeline_started = time.perf_counter()
        pipeline_result = self.pipeline.process_text(utterance, synthesize=True, session_id=session_id)
        pipeline_ms = (time.perf_counter() - pipeline_started) * 1000.0

        llm_latency_ms = float((pipeline_result.trace.get("llm") or {}).get("latency_ms") or 0.0)
        tts_latency_ms = float((pipeline_result.trace.get("tts") or {}).get("latency_ms") or 0.0)
        agent_trace = dict(pipeline_result.trace.get("agent") or {})
        plan = dict(agent_trace.get("plan") or {})
        route_label = str(plan.get("mode") or ("cloud" if pipeline_result.route.needs_cloud else "local"))
        self._persist_runtime_conversation(utterance, pipeline_result.final_answer)
        bridge_session_id = getattr(self.pipeline.agent.tool_proxy.bridge.config, "session_id", None)
        if bridge_session_id is not None:
            self._active_session_id = int(bridge_session_id)
        if agent_trace.get("used_tool") and plan.get("mode") in {"local_tool", "local_tool_then_cloud_reply"}:
            tool_latency_ms = float(agent_trace.get("latency_ms") or 0.0)
            tool_used = str(plan.get("tool_name") or "")

        tool_results = list(agent_trace.get("tool_results") or [])
        if agent_trace.get("used_tool") and tool_used:
            event_tool = fine_intent if tool_used == "ha_device_action" else tool_used
            event_args = dict(slots if tool_used == "ha_device_action" else (plan.get("tool_args") or {}))
            primary = tool_results[0] if tool_results else {}
            status = str(primary.get("status") or "succeeded").strip().lower()
            if status == "succeeded":
                result_payload = primary.get("result") or {}
                if tool_used == "set_reminder":
                    try:
                        self.reminder_scheduler.ingest_reminder(result_payload)
                    except Exception:
                        pass
                elif tool_used == "cancel_reminder":
                    try:
                        self.handle_removed_reminders(list(result_payload.get("removed") or []), reason="cancelled")
                    except Exception:
                        pass
                self.hub.publish(
                    {
                        "type": "tool_executed",
                        "data": {
                            "tool": event_tool,
                            "tool_name": tool_used,
                            "args": event_args,
                            "result": result_payload,
                            "tool_results": tool_results,
                        },
                    }
                )
            else:
                error = primary.get("error") or {}
                message = error.get("errorMessage") or error.get("message") or "工具执行失败"
                self.hub.publish(
                    {
                        "type": "tool_failed",
                        "data": {
                            "tool": event_tool,
                            "tool_name": tool_used,
                            "args": event_args,
                            "result": primary.get("result") or {},
                            "tool_results": tool_results,
                            "message": message,
                        },
                    }
                )

        self._publish_turn(
            turn_id=turn_id,
            user_input=utterance,
            response_text=pipeline_result.final_answer,
            tts_audio_bytes=pipeline_result.tts_audio,
            tool_used=tool_used,
            fine_intent=fine_intent,
            slots=slots,
            asr_latency_ms=0,
            intent_latency_ms=float((pipeline_result.trace.get("intent") or {}).get("latency_ms") or fine_intent_ms),
            llm_latency_ms=llm_latency_ms,
            tool_latency_ms=tool_latency_ms,
            tts_latency_ms=tts_latency_ms,
            route_label=route_label,
            turn_started=turn_started,
            agent_trace=agent_trace,
            masked_text=pipeline_result.masked_text,
            mask_map=pipeline_result.mask_map,
        )

        self._emit_diag(
            turn_id=turn_id,
            asr_final_text=utterance,
            intent=fine_intent,
            slots=slots,
            route=route_label,
            coarse_intent=pipeline_result.intent.label_name,
            pipeline_latency_ms=round(pipeline_ms, 2),
            masked_text=pipeline_result.masked_text,
            mask_count=len(pipeline_result.mask_map),
            mask_aliases=sorted(pipeline_result.mask_map.keys()),
            agent_trace=agent_trace,
        )
        self._emit_voice_state("listening", "等待下一次唤醒。")
        return {
            "accepted": True,
            "text": incoming,
            "route": "synthetic_wake",
            "turn_id": turn_id,
            "agent_trace": agent_trace,
            "mask_count": len(pipeline_result.mask_map),
        }

    def inject_fall(self, confidence: float, location: str) -> Dict[str, Any]:
        payload = {
            "type": "emergency_alert",
            "data": {
                "type": "emergency_alert",
                "priority": "critical",
                "message": "检测到跌倒，正在启动紧急处理流程。",
                "actions": ["记录风险事件", "准备告警", "通知家属"],
                "location": location,
                "source": "manual_test",
                "confidence": confidence,
                "countdown_seconds": 10,
            },
        }
        self.hub.publish(payload)
        return {
            "accepted": True,
            "action": "fall_detected",
            "confidence": confidence,
            "location": location,
        }


model_specs = _load_model_specs(MODELS_YAML)
fall_detectors: Dict[str, FallDetector] = {}

bge_embedder = BgeOnnxEmbedder()
voice_pipeline = VoiceAgentPipeline(
    asr_module=ASRModule(),
    intent_module=IntentModule(),
    mask_module=MaskModule(),
    llm_agent=LLMAgent(),
    tts_module=TTSModule(),
)
knowledge_base = KnowledgeBaseManager(store=voice_pipeline.agent.store, retriever=voice_pipeline.agent.retriever)
runtime_hub = RuntimeEventHub()
runtime_orchestrator = RuntimeOrchestrator(voice_pipeline, runtime_hub)
family_service = FamilyAssistantService(
    bridge=voice_pipeline.agent.tool_proxy.bridge,
    broadcast_callback=runtime_orchestrator.broadcast_family_message,
)

app = FastAPI(title="Model Service", version="0.2.0")


@app.on_event("startup")
def startup_event() -> None:
    runtime_orchestrator.start()
    mic_status = runtime_orchestrator.microphone_listener.status()
    runtime_hub.publish(
        {
            "type": "runtime_status",
            "data": {
                "message": "新语音主服务已启动：ASR -> Intent -> Mask(按需) -> Cloud LLM(按需) -> TTS。",
                "audio_mode": "microphone" if mic_status.get("available") else "degraded",
                "video_mode": "camera",
                "microphone": mic_status,
            },
        }
    )


@app.on_event("shutdown")
def shutdown_event() -> None:
    try:
        runtime_orchestrator.stop()
    except Exception:
        pass
    try:
        voice_pipeline.tts.shutdown()
    except Exception:
        pass


def _ort_available_providers() -> List[str]:
    try:
        import onnxruntime as ort

        return list(ort.get_available_providers())
    except Exception:
        return []


def _compute_mode_from_providers(providers: Sequence[str]) -> str:
    provider_set = {str(item) for item in providers if item}
    if {"CUDAExecutionProvider", "TensorrtExecutionProvider"} & provider_set:
        return "gpu"
    return "cpu"


def _llm_status() -> Dict[str, Any]:
    llm = voice_pipeline.llm
    has_client = getattr(llm, "_llm", None) is not None
    return {
        "available": bool(has_client),
        "backend": "deepseek-api",
        "path": str(llm.config_path),
        "mode": "cloud",
        "server_base_url": "",
        "server_model": "",
        "runtime": "langchain-deepseek",
        "provider": "https",
        "compute": "cloud",
        "detail": f"config={llm.config_path}",
    }


@app.get("/health")
def health() -> Dict[str, Any]:
    loaded = {mid: bool(spec.path and os.path.exists(spec.path)) for mid, spec in model_specs.items()}
    return {
        "status": "healthy",
        "models_yaml": MODELS_YAML,
        "models": list(model_specs.keys()),
        "onnx_loaded": loaded,
        "fall_detectors": list(fall_detectors.keys()),
        "runtime": runtime_hub.status(),
    }


@app.get("/v1/models")
def models() -> Dict[str, Any]:
    entries: List[Dict[str, Any]] = []
    for spec in model_specs.values():
        entries.append(
            {
                "id": spec.model_id,
                "task": spec.task,
                "backend": spec.backend,
                "path": spec.path,
                "dim": spec.dim,
                "labels": list(spec.labels),
            }
        )

    builtin_models = [
        {
            "id": "bge_onnx_v1",
            "task": "embedding",
            "backend": "onnxruntime",
            "path": bge_embedder.model_path,
            "dim": 512,
            "labels": [],
        },
        {
            "id": "rbt4_intent_v1",
            "task": "intent",
            "backend": "onnxruntime+lr",
            "path": str(voice_pipeline.intent.onnx_dir),
            "dim": None,
            "labels": list(voice_pipeline.intent.label_map.values()),
        },
        {
            "id": "sensevoice_asr_v1",
            "task": "asr",
            "backend": "funasr-onnx",
            "path": voice_pipeline.asr._worker.asr_model_path,
            "dim": None,
            "labels": [],
        },
        {
            "id": "fall_v1",
            "task": "fall",
            "backend": "onnxruntime",
            "path": os.getenv("FALL_MODEL_PATH", "models/yolov8n-pose.onnx"),
            "dim": None,
            "labels": [],
        },
    ]

    existing_ids = {entry["id"] for entry in entries}
    for item in builtin_models:
        if item["id"] not in existing_ids:
            entries.append(item)

    return {"models": entries}


@app.get("/v1/voice-stack/status")
def voice_stack_status() -> Dict[str, Any]:
    providers = _ort_available_providers()
    asr_path = voice_pipeline.asr._worker.asr_model_path
    asr_compute = "gpu" if os.getenv("SENSEVOICE_DEVICE_ID", "0") not in {"-1", ""} else "cpu"

    components = {
        "asr": {
            "available": bool(asr_path and os.path.exists(asr_path)),
            "backend": "funasr-onnx",
            "runtime": "onnxruntime",
            "path": asr_path,
            "provider": "CUDAExecutionProvider" if asr_compute == "gpu" else "CPUExecutionProvider",
            "compute": asr_compute,
            "detail": f"ort={','.join(providers)}" if providers else "",
        },
        "tts": {
            "available": voice_pipeline.tts.available(),
            "backend": "sherpa-onnx",
            "runtime": "sherpa-onnx",
            "path": voice_pipeline.tts._engine.model_path,
            "provider": os.getenv("SHERPA_TTS_PROVIDER", "cuda"),
            "compute": "gpu" if voice_pipeline.tts._engine.supports_gpu() else "cpu",
            "detail": "persistent subprocess",
        },
        "embedding": {
            "available": bge_embedder.available(),
            "backend": "onnxruntime",
            "runtime": "onnxruntime",
            "path": bge_embedder.model_path,
            "providers": providers,
            "compute": _compute_mode_from_providers(providers),
            "detail": f"providers={','.join(providers)}" if providers else "",
        },
        "llm": _llm_status(),
    }

    return {
        "status": "ready" if all(item.get("available") for item in components.values()) else "partial",
        "ort_available_providers": providers,
        "components": components,
    }


@app.get("/v1/runtime/status")
def runtime_status() -> Dict[str, Any]:
    return runtime_hub.status()


@app.get("/v1/runtime/reminders")
def runtime_reminders() -> Dict[str, Any]:
    try:
        items = runtime_orchestrator.pipeline.agent.tool_proxy.bridge.list_reminders()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"list reminders failed: {exc}") from exc
    return {"items": items, "count": len(items)}


@app.delete("/v1/runtime/reminders/{reminder_id}")
def runtime_delete_reminder(reminder_id: int) -> Dict[str, Any]:
    try:
        response = runtime_orchestrator.cancel_reminder(reminder_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"cancel reminder failed: {exc}") from exc
    status = str(response.get("status") or "").lower()
    result = response.get("result") or {}
    removed = list(result.get("removed") or [])
    if status != "succeeded" or not removed:
        raise HTTPException(status_code=404, detail="reminder not found")
    return {"ok": True, "removed": removed}


@app.get("/v1/runtime/events/poll")
def runtime_events_poll(
    since: int = Query(default=0, ge=0),
    limit: int = Query(default=100, ge=1, le=500),
) -> Dict[str, Any]:
    return runtime_hub.poll(since=since, limit=limit)


@app.get("/v1/runtime/events/stream")
def runtime_events_stream() -> StreamingResponse:
    return runtime_hub.event_stream_response()


@app.post("/v1/runtime/speech-text")
def runtime_speech_text(req: RuntimeSpeechRequest) -> Dict[str, Any]:
    try:
        return runtime_orchestrator.handle_text(req.text.strip(), require_wake=False, session_id=req.session_id)
    except RuntimeError as exc:
        runtime_hub.set_error(str(exc))
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/runtime/wake-text")
def runtime_wake_text(req: RuntimeWakeTextRequest) -> Dict[str, Any]:
    try:
        return runtime_orchestrator.handle_text(req.text.strip(), require_wake=True)
    except RuntimeError as exc:
        runtime_hub.set_error(str(exc))
        raise HTTPException(status_code=503, detail=str(exc)) from exc


@app.post("/v1/runtime/simulate-fall")
def runtime_simulate_fall(req: Optional[RuntimeFallInjectRequest] = None) -> Dict[str, Any]:
    req = req or RuntimeFallInjectRequest()
    return runtime_orchestrator.inject_fall(confidence=req.confidence, location=req.location.strip())


@app.get("/v1/family/overview")
def family_overview(
    elderly_user_id: int = Query(default=DEFAULT_ELDERLY_USER_ID, ge=1),
) -> Dict[str, Any]:
    try:
        return family_service.get_overview(elderly_user_id=elderly_user_id).to_dict()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"family overview failed: {exc}") from exc


@app.get("/v1/family/highlights")
def family_highlights(
    elderly_user_id: int = Query(default=DEFAULT_ELDERLY_USER_ID, ge=1),
) -> Dict[str, Any]:
    try:
        return family_service.get_highlights(elderly_user_id=elderly_user_id)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"family highlights failed: {exc}") from exc


@app.post("/v1/family/chat")
def family_chat(req: FamilyChatRequest) -> Dict[str, Any]:
    try:
        reply = family_service.chat(
            family_user_id=req.family_user_id,
            elderly_user_id=req.elderly_user_id,
            message=req.message.strip(),
        )
        if (
            reply.used_tool
            and reply.tool_name
            and reply.tool_result
            and runtime_orchestrator.serves_user(req.elderly_user_id)
        ):
            runtime_orchestrator.sync_tool_side_effects(reply.tool_name, reply.tool_result)
        return reply.to_dict()
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"family chat failed: {exc}") from exc


@app.post("/v1/family/actions/broadcast")
def family_broadcast(req: FamilyBroadcastRequest) -> Dict[str, Any]:
    try:
        return family_service.broadcast_to_elder(
            family_user_id=req.family_user_id,
            elderly_user_id=req.elderly_user_id,
            text=req.text.strip(),
        )
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"family broadcast failed: {exc}") from exc


@app.post("/v1/agent/knowledge/import")
def agent_knowledge_import(req: KnowledgeImportRequest) -> Dict[str, Any]:
    try:
        if req.path:
            result = knowledge_base.import_file(
                path=req.path,
                title=req.title,
                namespace=req.namespace,
                privacy_level=req.privacy_level,
                chunk_size=req.chunk_size,
                chunk_overlap=req.chunk_overlap,
                metadata=req.metadata,
            )
        else:
            if not str(req.text or "").strip():
                raise HTTPException(status_code=400, detail="either path or text is required")
            title = str(req.title or "inline_knowledge").strip()
            result = knowledge_base.import_text(
                title=title,
                text=req.text or "",
                namespace=req.namespace,
                privacy_level=req.privacy_level,
                chunk_size=req.chunk_size,
                chunk_overlap=req.chunk_overlap,
                metadata=req.metadata,
            )
        return {"status": "ok", **result}
    except HTTPException:
        raise
    except (FileNotFoundError, ValueError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"knowledge import failed: {exc}") from exc


@app.post("/v1/agent/knowledge/import-upload")
async def agent_knowledge_import_upload(
    file: UploadFile = File(...),
    title: Optional[str] = Form(default=None),
    namespace: str = Form(default="public_kb"),
    privacy_level: str = Form(default="public"),
    chunk_size: int = Form(default=360),
    chunk_overlap: int = Form(default=60),
    metadata_json: str = Form(default="{}"),
) -> Dict[str, Any]:
    try:
        metadata = json.loads(metadata_json or "{}")
        if not isinstance(metadata, dict):
            raise ValueError("metadata_json must decode to an object")
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    payload = await file.read()
    text = payload.decode("utf-8", errors="ignore")
    if not text.strip():
        raise HTTPException(status_code=400, detail="uploaded knowledge file is empty")

    try:
        result = knowledge_base.import_text(
            title=(title or file.filename or "uploaded_knowledge").strip(),
            text=text,
            namespace=namespace,
            privacy_level=privacy_level,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            metadata={"filename": file.filename, **metadata},
            source=file.filename or "uploaded_file",
        )
        return {"status": "ok", "filename": file.filename, **result}
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"knowledge upload import failed: {exc}") from exc


@app.post("/v1/embedding")
def embedding(req: EmbeddingRequest) -> Dict[str, Any]:
    spec = model_specs.get(req.model_id)
    if spec is None:
        spec = ModelSpec(
            model_id=req.model_id,
            task="embedding",
            backend="onnxruntime",
            path=bge_embedder.model_path,
            dim=512,
            normalize=True,
            labels=(),
        )

    if req.texts is not None:
        texts = req.texts
    elif req.text is not None:
        texts = [req.text]
    else:
        raise HTTPException(status_code=400, detail="either text or texts is required")

    dim = int(spec.dim or 384)
    print(f"[embedding] start model_id={req.model_id} texts={len(texts)} rss_mb={_process_rss_mb():.1f}")
    if spec.task == "embedding" and bge_embedder.available():
        try:
            raw = bge_embedder.embed_many(texts)
            embeddings = raw.astype(np.float32).tolist()
            dim = int(raw.shape[1])
            del raw
            _trim_process_memory()
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"embedding failed: {exc}") from exc
    else:
        embeddings = [_hash_embedding(text, dim=dim, normalize=spec.normalize) for text in texts]
    print(f"[embedding] done model_id={req.model_id} texts={len(texts)} rss_mb={_process_rss_mb():.1f}")
    return {"model_id": spec.model_id, "dim": dim, "embeddings": embeddings}


@app.post("/v1/intent")
def intent(req: IntentRequest) -> Dict[str, Any]:
    coarse = voice_pipeline.intent.classify(req.text)
    fine_label, fine_scores = classify_intent(req.text)
    slots = extract_slots(req.text, fine_label)
    return {
        "model_id": req.model_id,
        "label": coarse.label_name,
        "scores": coarse.scores,
        "fine_label": fine_label,
        "fine_scores": fine_scores,
        "slots": slots,
    }


def _load_wav_audio(path: str) -> Tuple[np.ndarray, int]:
    if not os.path.exists(path):
        raise HTTPException(status_code=400, detail=f"audio file not found: {path}")
    try:
        with wave.open(path, "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            sample_rate = wav_file.getframerate()
            frame_count = wav_file.getnframes()
            frames = wav_file.readframes(frame_count)
    except wave.Error as exc:
        raise HTTPException(status_code=400, detail=f"invalid wav file: {exc}") from exc

    if sample_width != 2:
        raise HTTPException(status_code=400, detail="only 16-bit PCM wav is supported")

    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return audio, sample_rate


def _load_wav_audio_bytes(payload: bytes) -> Tuple[np.ndarray, int]:
    try:
        with wave.open(io.BytesIO(payload), "rb") as wav_file:
            channels = wav_file.getnchannels()
            sample_width = wav_file.getsampwidth()
            sample_rate = wav_file.getframerate()
            frame_count = wav_file.getnframes()
            frames = wav_file.readframes(frame_count)
    except wave.Error as exc:
        raise HTTPException(status_code=400, detail=f"invalid wav file: {exc}") from exc

    if sample_width != 2:
        raise HTTPException(status_code=400, detail="only 16-bit PCM wav is supported")

    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    if channels > 1:
        audio = audio.reshape(-1, channels).mean(axis=1)
    return audio, sample_rate


@app.post("/v1/asr/transcribe")
def asr_transcribe(req: AsrTranscribeRequest) -> Dict[str, Any]:
    if req.source.type != "audio_file":
        raise HTTPException(status_code=400, detail="source.type only supports audio_file")
    audio_data, detected_sample_rate = _load_wav_audio(req.source.path)
    result = voice_pipeline.asr.transcribe_array(audio_data, sample_rate=detected_sample_rate or req.sample_rate)
    return {
        "model_id": req.model_id,
        "source_path": req.source.path,
        "sample_rate": detected_sample_rate,
        "result": result,
    }


@app.post("/v1/asr/transcribe-upload")
async def asr_transcribe_upload(
    model_id: str = Form(...),
    sample_rate: int = Form(default=16000),
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    payload = await file.read()
    audio_data, detected_sample_rate = _load_wav_audio_bytes(payload)
    result = voice_pipeline.asr.transcribe_array(audio_data, sample_rate=detected_sample_rate or sample_rate)
    return {
        "model_id": model_id,
        "filename": file.filename,
        "sample_rate": detected_sample_rate,
        "result": result,
    }


def _resolve_fall_model_path(model_id: str) -> str:
    spec = model_specs.get(model_id)
    if spec and spec.path:
        return spec.path
    if model_id == "fall_v1":
        return os.getenv("FALL_MODEL_PATH", "models/yolov8n-pose.onnx")
    raise HTTPException(status_code=404, detail=f"unknown fall model_id: {model_id}")


def _get_fall_detector(model_id: str) -> FallDetector:
    if model_id in fall_detectors:
        return fall_detectors[model_id]
    model_path = _resolve_fall_model_path(model_id)
    try:
        detector = FallDetector(model_path=model_path)
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"fall detector init failed: {exc}") from exc
    fall_detectors[model_id] = detector
    return detector


@app.get("/v1/fall-detect/runtime")
def fall_detect_runtime(model_id: str = Query(default="fall_v1", min_length=1)) -> Dict[str, Any]:
    detector = _get_fall_detector(model_id)
    runtime = detector.runtime
    gpu_enabled = "CUDAExecutionProvider" in runtime or "TensorrtExecutionProvider" in runtime
    return {
        "model_id": model_id,
        "backend": detector.backend_name,
        "runtime": runtime,
        "model_path": detector.model_path,
        "display_mode": "ONNXRuntime / GPU 优先" if gpu_enabled else "ONNXRuntime / CPU",
        "badge": "GPU 优先" if gpu_enabled else "CPU",
        "badge_tone": "ok" if gpu_enabled else "warn",
    }


@app.post("/v1/fall-detect/analyze")
def fall_detect_analyze(req: FallDetectRequest) -> Dict[str, Any]:
    if req.source.type != "video_file":
        raise HTTPException(status_code=400, detail="source.type only supports video_file")
    detector = _get_fall_detector(req.model_id)
    started = time.time()
    try:
        result = analyze_video_file(detector=detector, file_path=req.source.path, max_frames=req.max_frames)
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"fall analyze failed: {exc}") from exc
    result["model_id"] = req.model_id
    result["latency_ms"] = int((time.time() - started) * 1000.0)
    return result


@app.post("/v1/fall-detect/analyze-frame-upload")
async def fall_detect_analyze_frame_upload(
    model_id: str = Form(default="fall_v1"),
    file: UploadFile = File(...),
) -> Dict[str, Any]:
    payload = await file.read()
    if not payload:
        raise HTTPException(status_code=400, detail="empty image file")
    frame_data = np.frombuffer(payload, dtype=np.uint8)
    frame = cv2.imdecode(frame_data, cv2.IMREAD_COLOR)
    if frame is None:
        raise HTTPException(status_code=400, detail="invalid image file")

    detector = _get_fall_detector(model_id)
    started = time.time()
    try:
        analysis = detector.analyze_frame(frame)
        overlay = detector.draw_overlay(frame, analysis)
        ok, jpeg = cv2.imencode(".jpg", overlay, [int(cv2.IMWRITE_JPEG_QUALITY), 82])
        if not ok:
            raise RuntimeError("overlay encode failed")
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"fall frame analyze failed: {exc}") from exc

    people_data = []
    for person in analysis.people:
        people_data.append(
            {
                "bbox": [round(float(v), 1) for v in person.bbox_xyxy],
                "keypoints_xy": person.keypoints_xy.tolist(),
                "keypoints_conf": person.keypoints_conf.tolist(),
                "confidence": round(float(person.confidence), 3),
            }
        )

    return {
        "model_id": model_id,
        "filename": file.filename,
        "fall_score": round(float(analysis.fall_score), 4),
        "is_fall": bool(analysis.is_fall),
        "people_count": len(analysis.people),
        "analysis_latency_ms": int(float(analysis.latency_ms)),
        "latency_ms": int((time.time() - started) * 1000.0),
        "overlay_jpeg_b64": base64.b64encode(jpeg.tobytes()).decode("ascii"),
        "people": people_data,
    }


def _camera_stream_direct(detector: FallDetector, source: Any, jpeg_quality: int, max_fps: float):
    medication_detector = MedicationActionDetector()
    cap = None
    try:
        cap = open_camera_capture(source)
        frame_interval = 1.0 / max_fps if max_fps > 0 else 0.0
        while True:
            started = time.time()
            ok, frame = cap.read()
            if not ok:
                break
            analysis = detector.analyze_frame(frame)
            medication_analysis = medication_detector.analyze_frame(frame, analysis)
            try:
                runtime_orchestrator.handle_fall_observation(analysis)
            except Exception:
                pass
            try:
                runtime_orchestrator.handle_medication_observation(medication_analysis)
            except Exception:
                pass
            highlight = "fall" if analysis.is_fall else ("medication" if medication_analysis.is_taking_medicine else "normal")
            view = detector.draw_overlay_with_state(
                frame,
                analysis,
                highlight=highlight,
                label_override="MEDICATION" if highlight == "medication" else None,
                score_override=medication_analysis.medicine_score if highlight == "medication" else analysis.fall_score,
            )
            encoded, buffer = cv2.imencode(".jpg", view, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
            if not encoded:
                continue
            yield b"--frame\r\n" b"Content-Type: image/jpeg\r\n\r\n" + buffer.tobytes() + b"\r\n"

            elapsed = time.time() - started
            if frame_interval > elapsed:
                time.sleep(frame_interval - elapsed)
    finally:
        if cap is not None:
            cap.release()


@app.get("/v1/fall-detect/camera/stream")
def fall_detect_camera_stream(
    camera: str = Query(default="0", min_length=1),
    model_id: str = Query(default="fall_v1", min_length=1),
    jpeg_quality: int = Query(default=80, ge=30, le=95),
    max_fps: float = Query(default=8.0, ge=1.0, le=20.0),
) -> StreamingResponse:
    source = parse_camera_source(camera)
    # Preflight camera open so frontend gets explicit 4xx/5xx instead of a silent empty stream.
    probe = None
    try:
        probe = open_camera_capture(source)
    except Exception as exc:
        raise HTTPException(status_code=503, detail=f"camera unavailable: {exc}") from exc
    finally:
        if probe is not None:
            probe.release()

    detector = _get_fall_detector(model_id)
    return StreamingResponse(
        _camera_stream_direct(detector=detector, source=source, jpeg_quality=jpeg_quality, max_fps=max_fps),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
    )
