from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from app.integration.event_bridge import JavaToolBridge

from .schemas import FamilyRawContext


def _parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace(" ", "T")
    try:
        return datetime.fromisoformat(normalized)
    except Exception:
        return None


@dataclass
class FamilyDataCollector:
    bridge: JavaToolBridge

    def collect_recent_context(
        self,
        *,
        elderly_user_id: int,
        hours: int = 48,
        message_limit: int = 40,
        max_sessions: int = 4,
        reminder_limit: int = 3,
        risk_limit: int = 3,
        health_limit: int = 8,
    ) -> FamilyRawContext:
        user = self.bridge.get_user(elderly_user_id) or {}
        elderly_name = str(user.get("username") or f"老人{elderly_user_id}")
        cutoff = datetime.now() - timedelta(hours=max(1, hours))

        sessions = self.bridge.list_sessions(user_id=elderly_user_id)
        sessions_sorted = sorted(
            sessions,
            key=lambda item: _parse_dt(item.get("endedAt") or item.get("ended_at") or item.get("startedAt") or item.get("started_at")) or datetime.min,
            reverse=True,
        )[: max(1, max_sessions)]

        messages: List[Dict[str, Any]] = []
        for session in sessions_sorted:
            session_id = int(session.get("id") or session.get("sessionId") or 0)
            if session_id <= 0:
                continue
            try:
                items = self.bridge.list_messages(session_id=session_id)
            except Exception:
                items = []
            for item in items:
                record = dict(item)
                record["sessionId"] = record.get("sessionId") or record.get("session_id") or session_id
                messages.append(record)

        filtered_messages = []
        for item in messages:
            created_at = _parse_dt(item.get("createdAt") or item.get("created_at"))
            if created_at is not None and created_at < cutoff:
                continue
            filtered_messages.append(item)

        filtered_messages.sort(
            key=lambda item: _parse_dt(item.get("createdAt") or item.get("created_at")) or datetime.min,
            reverse=True,
        )
        filtered_messages = filtered_messages[: max(8, message_limit)]
        filtered_messages.reverse()

        reminders = self.bridge.list_reminders(user_id=elderly_user_id)
        reminders.sort(
            key=lambda item: _parse_dt(item.get("createdAt") or item.get("created_at")) or datetime.min,
            reverse=True,
        )

        risk_events = self.bridge.list_risk_events(user_id=elderly_user_id)
        risk_events.sort(
            key=lambda item: _parse_dt(item.get("detectedAt") or item.get("detected_at")) or datetime.min,
            reverse=True,
        )

        health_records = self.bridge.list_health_records(user_id=elderly_user_id)
        health_records.sort(
            key=lambda item: _parse_dt(item.get("recordedAt") or item.get("recorded_at")) or datetime.min,
            reverse=True,
        )

        return FamilyRawContext(
            elderly_user_id=int(elderly_user_id),
            elderly_name=elderly_name,
            recent_messages=filtered_messages,
            recent_reminders=reminders[: max(1, reminder_limit)],
            recent_risk_events=risk_events[: max(0, risk_limit)],
            recent_health_records=health_records[: max(0, health_limit)],
            collected_at=datetime.now().isoformat(timespec="seconds"),
        )
