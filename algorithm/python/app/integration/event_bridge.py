from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class JavaBridgeConfig:
    base_url: str = "http://localhost:8080"
    user_id: int = 1
    session_id: Optional[int] = None
    source: str = "python_agent_runtime"
    timeout_s: float = 6.0
    auto_create_session: bool = True


class JavaToolBridge:
    def __init__(self, config: JavaBridgeConfig) -> None:
        self.config = config

    def _effective_user_id(self, user_id: Optional[int] = None) -> int:
        return int(user_id if user_id is not None else self.config.user_id)

    def _json_request(
        self,
        method: str,
        path: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Any:
        url = f"{self.config.base_url.rstrip('/')}{path}"
        data = json.dumps(payload).encode("utf-8") if payload is not None else None
        req = urllib.request.Request(
            url=url,
            data=data,
            method=method,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_s) as resp:
                body = resp.read().decode("utf-8")
                return json.loads(body) if body else None
        except urllib.error.HTTPError as e:
            content = e.read().decode("utf-8", errors="ignore")
            raise RuntimeError(f"java bridge http error {e.code}: {content}") from e
        except Exception as e:
            raise RuntimeError(f"java bridge failure: {e}") from e

    def health(self) -> Any:
        return self._json_request("GET", "/actuator/health")

    def get_user(self, user_id: Optional[int] = None) -> Optional[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        data = self._json_request("GET", f"/api/users/{effective_user_id}")
        return data if isinstance(data, dict) else None

    def ensure_session(self) -> Optional[int]:
        if self.config.session_id is not None:
            return self.config.session_id
        if not self.config.auto_create_session:
            return None
        created = self._json_request("POST", f"/api/users/{self.config.user_id}/sessions", payload={})
        session_id = created.get("id") if isinstance(created, dict) else None
        self.config.session_id = int(session_id) if session_id is not None else None
        return self.config.session_id

    def list_messages(self, session_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_session_id = session_id if session_id is not None else self.ensure_session()
        if effective_session_id is None:
            return []
        data = self._json_request("GET", f"/api/sessions/{effective_session_id}/messages")
        return data if isinstance(data, list) else []

    def create_message(
        self,
        role: str,
        content: str,
        session_id: Optional[int] = None,
    ) -> Optional[Dict[str, Any]]:
        effective_session_id = session_id if session_id is not None else self.ensure_session()
        if effective_session_id is None:
            return None
        payload = {"role": role, "content": content}
        return self._json_request("POST", f"/api/sessions/{effective_session_id}/messages", payload=payload)

    def search_rag_context(
        self,
        *,
        query: str,
        scope: str = "memory",
        limit: int = 3,
        session_id: Optional[int] = None,
        query_vector: Optional[List[float]] = None,
    ) -> List[Dict[str, Any]]:
        effective_session_id = session_id if session_id is not None else self.ensure_session()
        payload = {
            "userId": self.config.user_id,
            "sessionId": effective_session_id,
            "query": query,
            "scope": scope,
            "limit": limit,
        }
        if query_vector:
            payload["queryVector"] = query_vector
        data = self._json_request("POST", "/api/rag/search", payload=payload)
        if not isinstance(data, dict):
            return []
        cards = data.get("cards")
        return cards if isinstance(cards, list) else []

    def list_health_records(self, record_type: str = "", *, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        query = ""
        if record_type:
            query = "?" + urllib.parse.urlencode({"recordType": record_type})
        data = self._json_request("GET", f"/api/users/{effective_user_id}/health-records{query}")
        if not isinstance(data, list):
            return []
        if not record_type:
            return data
        return [item for item in data if str(item.get("dataType", "")) == record_type]

    def list_reminders(self, *, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        data = self._json_request("GET", f"/api/users/{effective_user_id}/medication-reminders")
        return data if isinstance(data, list) else []

    def delete_reminder(self, reminder_id: int, *, user_id: Optional[int] = None) -> bool:
        if int(reminder_id) <= 0:
            return False
        effective_user_id = self._effective_user_id(user_id)
        self._json_request("DELETE", f"/api/users/{effective_user_id}/medication-reminders/{int(reminder_id)}")
        return True

    def list_emergency_contacts(self, *, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        data = self._json_request("GET", f"/api/users/{effective_user_id}/emergency-contacts")
        return data if isinstance(data, list) else []

    def list_risk_events(self, *, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        data = self._json_request("GET", f"/api/users/{effective_user_id}/risk-events")
        return data if isinstance(data, list) else []

    def list_sessions(self, *, user_id: Optional[int] = None) -> List[Dict[str, Any]]:
        effective_user_id = self._effective_user_id(user_id)
        data = self._json_request("GET", f"/api/users/{effective_user_id}/sessions")
        return data if isinstance(data, list) else []

    def execute_tool(
        self,
        tool_name: str,
        args: Dict[str, Any],
        *,
        request_id: str,
        trigger: Optional[Dict[str, Any]] = None,
        context: Optional[Dict[str, Any]] = None,
        source: Optional[str] = None,
        session_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        request_body: Dict[str, Any] = {
            "requestId": request_id,
            "sessionId": session_id if session_id is not None else self.ensure_session(),
            "userId": self.config.user_id,
            "source": source or self.config.source,
            "trigger": trigger,
            "tool": {
                "name": tool_name,
                "args": args,
            },
            "context": context or {},
        }
        return self._json_request("POST", "/api/agent/tools/execute", payload=request_body) or {}

    def send_fall_event(
        self,
        score: float,
        event_id: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        return self.execute_tool(
            "create_risk_event",
            {
                "eventType": "fall",
                "confirmed": False,
                "confidence": float(score),
            },
            request_id=f"fall_req_{event_id}",
            trigger={
                "type": "video_event",
                "timestamp": int(time.time()),
                "eventId": event_id,
                "priority": "high",
                "action": "fall_detected",
                "payload": payload or {"score": score},
            },
            context={"event_source": "yolo_pose_camera"},
            source="video_pipeline",
        )
