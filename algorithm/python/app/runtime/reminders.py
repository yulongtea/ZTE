from __future__ import annotations

import base64
import heapq
import re
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any, Callable, Dict, List, Optional

from app.integration.event_bridge import JavaToolBridge


_FULL_DATETIME_FORMATS = (
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d %H:%M:%S",
    "%Y/%m/%d %H:%M",
    "%Y/%m/%d %H:%M:%S",
    "%Y-%m-%dT%H:%M",
    "%Y-%m-%dT%H:%M:%S",
)


def normalize_frequency(value: str) -> str:
    raw = str(value or "").strip().lower()
    if raw in {"daily", "everyday", "day", "每日", "每天"}:
        return "daily"
    if raw in {"weekly", "week", "每周", "每星期"}:
        return "weekly"
    return "once"


@dataclass(order=True)
class ScheduledReminder:
    due_ts: float
    key: str = field(compare=False)
    reminder_id: int = field(compare=False)
    title: str = field(compare=False)
    message: str = field(compare=False)
    action: str = field(compare=False)
    session_id: Optional[int] = field(compare=False, default=None)
    frequency: str = field(compare=False, default="once")
    reminder: Dict[str, Any] = field(compare=False, default_factory=dict)
    due_iso: str = field(compare=False, default="")


class ReminderScheduler:
    def __init__(
        self,
        *,
        bridge: JavaToolBridge,
        publish_event: Callable[[Dict[str, Any]], Any],
        synthesize_tts: Callable[[str], Optional[bytes]],
        ensure_session_id: Callable[[], Optional[int]],
        poll_interval_s: float = 15.0,
        loop_interval_s: float = 1.0,
        stale_grace_s: float = 90.0,
    ) -> None:
        self.bridge = bridge
        self.publish_event = publish_event
        self.synthesize_tts = synthesize_tts
        self.ensure_session_id = ensure_session_id
        self.poll_interval_s = max(5.0, float(poll_interval_s))
        self.loop_interval_s = max(0.5, float(loop_interval_s))
        self.stale_grace_s = max(15.0, float(stale_grace_s))
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._lock = threading.RLock()
        self._heap: List[ScheduledReminder] = []
        self._scheduled_keys: set[str] = set()
        self._fired_keys: Dict[str, float] = {}

    def start(self) -> None:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run_loop, name="runtime-reminder-scheduler", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        thread = self._thread
        if thread is not None:
            thread.join(timeout=2.0)
        with self._lock:
            self._thread = None

    def refresh_now(self) -> None:
        now_ts = time.time()
        self._refresh_queue(now_ts)
        self._dispatch_due(now_ts)

    def forget_reminders(self, reminder_ids: List[int]) -> None:
        ids = {int(item) for item in reminder_ids if int(item) > 0}
        if not ids:
            return
        with self._lock:
            kept: List[ScheduledReminder] = []
            for task in self._heap:
                if task.reminder_id not in ids:
                    kept.append(task)
                self._scheduled_keys.discard(task.key)
            self._heap = kept
            heapq.heapify(self._heap)
            self._scheduled_keys = {task.key for task in self._heap}
            stale_fired = [key for key in self._fired_keys if any(key.startswith(f"{rid}@") for rid in ids)]
            for key in stale_fired:
                self._fired_keys.pop(key, None)

    def ingest_reminder(self, reminder: Dict[str, Any]) -> None:
        now_ts = time.time()
        now = datetime.now()
        normalized = dict(reminder or {})
        if self._looks_like_relative_minutes(str(normalized.get("reminderTime") or normalized.get("reminder_time") or "")):
            normalized.setdefault("createdAt", now.isoformat(timespec="seconds"))
            normalized.setdefault("created_at", normalized.get("createdAt"))
        scheduled = self._build_scheduled(normalized, now, now_ts)
        if scheduled is None:
            return
        self._schedule_candidate(scheduled, now_ts)

    def _run_loop(self) -> None:
        last_refresh = 0.0
        while not self._stop.is_set():
            now_ts = time.time()
            if now_ts - last_refresh >= self.poll_interval_s:
                self._refresh_queue(now_ts)
                last_refresh = now_ts
            self._dispatch_due(now_ts)
            self._stop.wait(self.loop_interval_s)

    def _refresh_queue(self, now_ts: float) -> None:
        try:
            reminders = self.bridge.list_reminders()
        except Exception:
            return
        now = datetime.now()
        self._prune_fired(now_ts)
        for item in reminders:
            scheduled = self._build_scheduled(item, now, now_ts)
            self._schedule_candidate(scheduled, now_ts)

    def _dispatch_due(self, now_ts: float) -> None:
        while True:
            with self._lock:
                if not self._heap or self._heap[0].due_ts > now_ts:
                    return
                task = heapq.heappop(self._heap)
                self._scheduled_keys.discard(task.key)
                self._fired_keys[task.key] = now_ts
            self._emit_reminder(task)
            if task.frequency == "once" and task.action != "eat_medicine":
                self._finalize_one_time(task, reason="completed")
            self._reschedule_if_needed(task)

    def _reschedule_if_needed(self, task: ScheduledReminder) -> None:
        if task.frequency not in {"daily", "weekly"}:
            return
        base = datetime.fromtimestamp(task.due_ts)
        delta = timedelta(days=1 if task.frequency == "daily" else 7)
        next_due = base + delta
        next_task = ScheduledReminder(
            due_ts=next_due.timestamp(),
            key=f"{task.reminder_id}@{next_due.isoformat(timespec='seconds')}",
            reminder_id=task.reminder_id,
            title=task.title,
            message=task.message,
            action=task.action,
            session_id=task.session_id,
            frequency=task.frequency,
            reminder=task.reminder,
            due_iso=next_due.isoformat(timespec="seconds"),
        )
        with self._lock:
            if next_task.key not in self._scheduled_keys and next_task.key not in self._fired_keys:
                heapq.heappush(self._heap, next_task)
                self._scheduled_keys.add(next_task.key)

    def _emit_reminder(self, task: ScheduledReminder) -> None:
        audio_b64 = None
        try:
            audio = self.synthesize_tts(task.message)
            if audio:
                audio_b64 = base64.b64encode(audio).decode("ascii")
        except Exception:
            audio_b64 = None

        session_id = task.session_id or self.ensure_session_id()
        if session_id:
            try:
                self.bridge.create_message("assistant", task.message, session_id=session_id)
            except Exception:
                pass

        self.publish_event(
            {
                "type": "care_reminder",
                "data": {
                    "message": task.message,
                    "title": task.title,
                    "audio_b64": audio_b64,
                    "action": task.action,
                    "reminder_id": task.reminder_id,
                    "session_id": session_id,
                    "due_at": task.due_iso,
                    "reminder": task.reminder,
                },
            }
        )

    def _finalize_one_time(self, task: ScheduledReminder, *, reason: str) -> None:
        try:
            self.bridge.delete_reminder(task.reminder_id)
        except Exception:
            return
        self.publish_event(
            {
                "type": "reminder_removed",
                "data": {
                    "reminder_id": task.reminder_id,
                    "title": task.title,
                    "reason": reason,
                    "due_at": task.due_iso,
                    "reminder": task.reminder,
                    "message": "这条一次性提醒已经完成，我先帮您从提醒列表里收起来了。",
                },
            }
        )

    def _build_scheduled(
        self,
        reminder: Dict[str, Any],
        now: datetime,
        now_ts: float,
    ) -> Optional[ScheduledReminder]:
        reminder_id = int(reminder.get("id") or reminder.get("reminderId") or reminder.get("reminder_id") or 0)
        if reminder_id <= 0:
            return None
        title = str(reminder.get("medicationName") or reminder.get("medication_name") or reminder.get("task") or "提醒").strip()
        reminder_time = str(reminder.get("reminderTime") or reminder.get("reminder_time") or "").strip()
        frequency = normalize_frequency(str(reminder.get("frequency") or "once"))
        created_at = self._parse_created_at(reminder.get("createdAt") or reminder.get("created_at"))
        if created_at is None and self._looks_like_relative_minutes(reminder_time):
            created_at = now
        due_at = self._resolve_due_time(reminder_time, frequency, created_at, now)
        if due_at is None:
            return None
        age_s = now_ts - due_at.timestamp()
        if age_s > self.stale_grace_s and frequency == "once":
            return None
        due_iso = due_at.isoformat(timespec="seconds")
        key = f"{reminder_id}@{due_iso}"
        session_id = reminder.get("sessionId") or reminder.get("session_id") or self.ensure_session_id()
        return ScheduledReminder(
            due_ts=due_at.timestamp(),
            key=key,
            reminder_id=reminder_id,
            title=title,
            message=self._build_message(title, reminder_time, frequency),
            action="eat_medicine" if ("药" in title or "服药" in title) else "general_reminder",
            session_id=int(session_id) if session_id is not None else None,
            frequency=frequency,
            reminder=dict(reminder),
            due_iso=due_iso,
        )

    def _schedule_candidate(self, scheduled: Optional[ScheduledReminder], now_ts: float) -> None:
        if scheduled is None:
            return
        with self._lock:
            fired_at = self._fired_keys.get(scheduled.key)
            if scheduled.key in self._scheduled_keys:
                return
            if fired_at is not None and now_ts - fired_at <= (self.stale_grace_s + self.poll_interval_s):
                return
            heapq.heappush(self._heap, scheduled)
            self._scheduled_keys.add(scheduled.key)

    def _prune_fired(self, now_ts: float) -> None:
        expiry_s = self.stale_grace_s + self.poll_interval_s
        with self._lock:
            expired = [key for key, fired_at in self._fired_keys.items() if now_ts - fired_at > expiry_s]
            for key in expired:
                self._fired_keys.pop(key, None)

    @staticmethod
    def _build_message(title: str, reminder_time: str, frequency: str) -> str:
        freq_label = {
            "daily": "每日提醒",
            "weekly": "每周提醒",
            "once": "提醒",
        }.get(frequency, "提醒")
        time_label = reminder_time or "现在"
        return f"{freq_label}：现在到 {time_label} 了，别忘了 {title}。"

    @staticmethod
    def _parse_created_at(value: Any) -> Optional[datetime]:
        text = str(value or "").strip()
        if not text:
            return None
        normalized = text.replace(" ", "T")
        try:
            return datetime.fromisoformat(normalized)
        except Exception:
            return None

    def _resolve_due_time(
        self,
        reminder_time: str,
        frequency: str,
        created_at: Optional[datetime],
        now: datetime,
    ) -> Optional[datetime]:
        text = str(reminder_time or "").strip()
        if not text:
            return None

        for fmt in _FULL_DATETIME_FORMATS:
            try:
                dt = datetime.strptime(text, fmt)
                return self._advance_recurring(dt, frequency, now)
            except ValueError:
                continue

        hhmm = re.fullmatch(r"(\d{1,2}):(\d{2})(?::(\d{2}))?", text)
        if hhmm:
            hour = int(hhmm.group(1))
            minute = int(hhmm.group(2))
            second = int(hhmm.group(3) or 0)
            dt = now.replace(hour=hour, minute=minute, second=second, microsecond=0)
            if dt <= now:
                delta = timedelta(days=1 if frequency != "weekly" else 7)
                dt = dt + delta
            return dt

        rel = re.fullmatch(r"(\d+)\s+minutes\s+later", text, flags=re.IGNORECASE)
        if rel:
            if created_at is None:
                return None
            dt = created_at + timedelta(minutes=int(rel.group(1)))
            if frequency in {"daily", "weekly"}:
                return self._advance_recurring(dt, frequency, now)
            return dt

        return None

    @staticmethod
    def _advance_recurring(dt: datetime, frequency: str, now: datetime) -> datetime:
        if frequency == "daily":
            while dt <= now:
                dt += timedelta(days=1)
            return dt
        if frequency == "weekly":
            while dt <= now:
                dt += timedelta(days=7)
            return dt
        return dt

    @staticmethod
    def _looks_like_relative_minutes(text: str) -> bool:
        return bool(re.fullmatch(r"(\d+)\s+minutes\s+later", str(text or "").strip(), flags=re.IGNORECASE))
