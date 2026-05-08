from __future__ import annotations

import time
from typing import Any, Dict, Optional


def build_video_event(
    action: str,
    priority: str,
    confidence: float,
    meta: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    return {
        "type": "video_event",
        "priority": priority,
        "timestamp": int(time.time()),
        "action": action,
        "confidence": round(float(confidence), 4),
        "meta": meta or {},
    }


def build_speech_event(
    text: str,
    is_final: bool = True,
    status: Optional[str] = None,
    turn_id: Optional[str] = None,
    session_id: Optional[str] = None,
    turn_started_at: Optional[float] = None,
    asr_latency_ms: Optional[int] = None,
) -> Dict[str, Any]:
    return {
        "type": "speech_text",
        "priority": "normal",
        "timestamp": int(time.time()),
        "text": text,
        "is_final": bool(is_final),
        "status": status or ("final" if is_final else "partial"),
        "turn_id": turn_id,
        "session_id": session_id,
        "turn_started_at": turn_started_at,
        "asr_latency_ms": asr_latency_ms,
    }
