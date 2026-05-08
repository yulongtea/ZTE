from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from app.agent.cloud_client import CloudLLMClient
from app.agent.privacy import PrivacyGuard
from app.agent.store import AgentStore
from app.agent.tool_proxy import ToolProxy
from app.intent.local_rules import extract_slots
from app.integration.event_bridge import JavaBridgeConfig, JavaToolBridge
from app.mask import MaskModule

from .analyzer import FamilyConversationAnalysis, FamilyConversationAnalyzer
from .collector import FamilyDataCollector
from .schemas import (
    FamilyAssistantReply,
    FamilyChatHighlight,
    FamilyElderSummary,
    FamilyMoodAssessment,
    FamilyOverview,
    FamilyReminderItem,
    FamilyRiskEventItem,
)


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
class FamilyAssistantService:
    bridge: JavaToolBridge
    broadcast_callback: Callable[..., Dict[str, Any]]

    def __post_init__(self) -> None:
        self.collector = FamilyDataCollector(self.bridge)
        self.analyzer = FamilyConversationAnalyzer()
        self.store = AgentStore()
        self.privacy = PrivacyGuard(mask_module=MaskModule(), store=self.store)
        self.cloud_client = CloudLLMClient()

    def get_overview(self, *, elderly_user_id: int) -> FamilyOverview:
        raw = self.collector.collect_recent_context(elderly_user_id=elderly_user_id)
        analysis = self.analyzer.analyze(raw)
        summary_text, used_cloud, _ = self._build_family_summary(
            raw,
            analysis,
            elderly_user_id=elderly_user_id,
            mode="overview",
        )
        return self._compose_overview(
            raw,
            analysis,
            summary_text=summary_text,
            summary_source="cloud" if used_cloud else "local",
        )

    def get_highlights(self, *, elderly_user_id: int) -> Dict[str, Any]:
        raw = self.collector.collect_recent_context(elderly_user_id=elderly_user_id)
        analysis = self.analyzer.analyze(raw)
        summary_text, used_cloud, cloud_trace = self._build_family_summary(
            raw,
            analysis,
            elderly_user_id=elderly_user_id,
            mode="digest",
        )
        return {
            "elderly_user_id": elderly_user_id,
            "elderly_name": raw.elderly_name,
            "generated_at": raw.collected_at,
            "summary": summary_text,
            "mood_assessment": self._mood_to_dict(analysis.mood),
            "highlights": [self._highlight_to_dict(item) for item in analysis.highlights],
            "evidence": list(analysis.evidence),
            "used_cloud": used_cloud,
            "trace": cloud_trace,
        }

    def chat(
        self,
        *,
        family_user_id: int,
        elderly_user_id: int,
        message: str,
    ) -> FamilyAssistantReply:
        text = str(message or "").strip()
        if not text:
            return FamilyAssistantReply(
                reply="您可以直接问我老人最近怎么样、看看最近聊天，或者让我帮您给老人加一个提醒。",
                mode="summary",
                trace={"intent": "empty"},
            )

        intent = self._detect_intent(text)
        trace: Dict[str, Any] = {"intent": intent, "elderly_user_id": int(elderly_user_id), "family_user_id": int(family_user_id)}

        if intent == "broadcast_to_elder":
            payload = self.broadcast_to_elder(
                family_user_id=family_user_id,
                elderly_user_id=elderly_user_id,
                text=self._extract_broadcast_text(text),
            )
            return FamilyAssistantReply(
                reply=str(
                    payload.get("message")
                    or f"好的，我已经替您转达给{payload.get('elderly_name') or '老人'}，并会马上在老人端播报。"
                ),
                mode="broadcast_action",
                used_tool=True,
                tool_name="broadcast_tts",
                tool_result=payload,
                trace=trace | {"used_tool": True},
            )

        tool_proxy = self._tool_proxy_for_user(elderly_user_id)
        if intent == "list_reminders":
            result = tool_proxy.execute("list_reminders", {})
            reply = tool_proxy.summarize_tool_result("list_reminders", result)
            overview = self.get_overview(elderly_user_id=elderly_user_id)
            return FamilyAssistantReply(
                reply=reply,
                mode="reminder_action",
                used_tool=True,
                tool_name="list_reminders",
                tool_result=result,
                overview=overview,
                trace=trace | {"used_tool": True},
            )

        if intent == "cancel_reminder":
            reminder_slots = extract_slots(text, "set_medication")
            args: Dict[str, Any] = {}
            if reminder_slots.get("task"):
                args["task"] = reminder_slots.get("task")
            if reminder_slots.get("reminderTime"):
                args["reminderTime"] = reminder_slots.get("reminderTime")
            if any(token in text for token in ["全部", "所有", "都取消", "都删掉"]):
                args["cancelAll"] = True
            result = tool_proxy.execute("cancel_reminder", args)
            reply = tool_proxy.summarize_tool_result("cancel_reminder", result)
            overview = self.get_overview(elderly_user_id=elderly_user_id)
            return FamilyAssistantReply(
                reply=reply,
                mode="reminder_action",
                used_tool=True,
                tool_name="cancel_reminder",
                tool_result=result,
                overview=overview,
                trace=trace | {"used_tool": True},
            )

        if intent == "create_reminder":
            reminder_slots = extract_slots(text, "set_medication")
            args: Dict[str, Any] = {
                "task": str(reminder_slots.get("task") or "提醒").strip(),
                "frequency": str(reminder_slots.get("frequency") or "once").strip() or "once",
            }
            if reminder_slots.get("reminderTime"):
                args["reminderTime"] = reminder_slots.get("reminderTime")
            elif reminder_slots.get("minutes") is not None:
                args["minutes"] = int(reminder_slots.get("minutes") or 0)
            result = tool_proxy.execute("set_reminder", args)
            reply = tool_proxy.summarize_tool_result("set_reminder", result)
            overview = self.get_overview(elderly_user_id=elderly_user_id)
            return FamilyAssistantReply(
                reply=reply,
                mode="reminder_action",
                used_tool=True,
                tool_name="set_reminder",
                tool_result=result,
                overview=overview,
                trace=trace | {"used_tool": True},
            )

        raw = self.collector.collect_recent_context(elderly_user_id=elderly_user_id)
        analysis = self.analyzer.analyze(raw)
        summary_text, used_cloud, cloud_trace = self._build_family_summary(
            raw,
            analysis,
            elderly_user_id=elderly_user_id,
            mode="digest" if intent == "chat_digest" else "overview",
            family_request=text,
        )
        overview = self._compose_overview(
            raw,
            analysis,
            summary_text=summary_text,
            summary_source="cloud" if used_cloud else "local",
        )

        if intent == "chat_digest":
            reply = self._compose_digest_reply(raw.elderly_name, summary_text, analysis)
            return FamilyAssistantReply(
                reply=reply,
                mode="chat_digest",
                used_cloud=used_cloud,
                overview=overview,
                highlights=analysis.highlights,
                trace=trace | {"used_tool": False, "used_cloud": used_cloud, "cloud_trace": cloud_trace},
            )

        reply = self._compose_status_reply(raw.elderly_name, summary_text, overview)
        return FamilyAssistantReply(
            reply=reply,
            mode="summary",
            used_cloud=used_cloud,
            overview=overview,
            highlights=analysis.highlights[:3],
            trace=trace | {"used_tool": False, "used_cloud": used_cloud, "cloud_trace": cloud_trace},
        )

    def broadcast_to_elder(
        self,
        *,
        family_user_id: int,
        elderly_user_id: int,
        text: str,
    ) -> Dict[str, Any]:
        family_user: Dict[str, Any] = {}
        try:
            family_user = self.bridge.get_user(family_user_id) or {}
        except Exception:
            family_user = {}
        family_name = str(family_user.get("username") or f"家属{family_user_id}").strip() or f"家属{family_user_id}"
        return self.broadcast_callback(
            text=text,
            family_user_id=family_user_id,
            family_user_name=family_name,
            elderly_user_id=elderly_user_id,
        )

    def _compose_overview(
        self,
        raw: Any,
        analysis: FamilyConversationAnalysis,
        *,
        summary_text: Optional[str] = None,
        summary_source: str = "local",
    ) -> FamilyOverview:
        reminder_items = [self._normalize_reminder_item(item) for item in raw.recent_reminders]
        risk_items = [self._normalize_risk_event(item) for item in raw.recent_risk_events]
        elder_summary = FamilyElderSummary(
            title="最近近况",
            text=(summary_text or self._compose_overview_summary(raw, analysis)).strip(),
        )
        return FamilyOverview(
            elderly_user_id=raw.elderly_user_id,
            elderly_name=raw.elderly_name,
            generated_at=raw.collected_at,
            elder_summary=elder_summary,
            mood_assessment=analysis.mood,
            summary_source=summary_source,
            recent_reminders=reminder_items,
            recent_risk_events=risk_items,
        )

    @staticmethod
    def _compose_status_reply(elderly_name: str, summary_text: str, overview: FamilyOverview) -> str:
        parts = [f"{elderly_name}最近整体情况我帮您看过了。", summary_text]
        if overview.mood_assessment.primary_label:
            parts.append(f"从最近聊天看，目前更接近“{overview.mood_assessment.primary_label}”。")
        if overview.recent_risk_events:
            parts.append("系统这边也保留了最近的异常事件记录，您可以在右侧最近事件里一起查看。")
        return "".join(parts)

    @staticmethod
    def _compose_digest_reply(elderly_name: str, summary_text: str, analysis: FamilyConversationAnalysis) -> str:
        parts = [f"我整理了 {elderly_name} 最近的聊天内容。", summary_text]
        if analysis.highlights:
            sample = "；".join(item.text[:22] for item in analysis.highlights[:2])
            parts.append(f"比较值得注意的原话包括：{sample}。")
        return "".join(parts)

    @staticmethod
    def _compose_overview_summary(raw: Any, analysis: FamilyConversationAnalysis) -> str:
        reminder_text = ""
        if raw.recent_reminders:
            latest = raw.recent_reminders[0]
            task = latest.get("medicationName") or latest.get("medication_name") or latest.get("task") or "提醒"
            reminder_text = f"最近提醒里包含“{task}”这类任务。"
        risk_text = "最近没有明显异常事件。" if not raw.recent_risk_events else "系统侧保留了最近的异常事件记录。"
        return analysis.summary_text + reminder_text + risk_text

    def _build_family_summary(
        self,
        raw: Any,
        analysis: FamilyConversationAnalysis,
        *,
        elderly_user_id: int,
        mode: str,
        family_request: str = "",
    ) -> Tuple[str, bool, Dict[str, Any]]:
        fallback = self._compose_overview_summary(raw, analysis)
        masked_facts, mask_map = self._build_masked_fact_package(
            raw,
            analysis,
            elderly_user_id=elderly_user_id,
            mode=mode,
            family_request=family_request,
        )
        prompt = self._build_family_cloud_prompt(masked_facts, mode=mode)
        cloud_result = self.cloud_client.run(prompt, allow_tools=False)
        cloud_answer = str(getattr(cloud_result, "answer", "") or "").strip()
        if (
            not cloud_answer
            or "当前云端大模型未配置" in cloud_answer
            or cloud_answer.startswith("云端调用失败")
        ):
            return fallback, False, {"mode": mode, "fallback": "empty_cloud_answer"}
        answer = self.privacy.unmask(cloud_answer, mask_map).strip()
        if not answer:
            return fallback, False, {"mode": mode, "fallback": "empty_after_unmask"}
        return answer, True, {
            "mode": mode,
            "latency_ms": float(cloud_result.latency_ms or 0.0),
            "masked_facts": masked_facts,
            "mask_count": len(mask_map),
        }

    def _build_masked_fact_package(
        self,
        raw: Any,
        analysis: FamilyConversationAnalysis,
        *,
        elderly_user_id: int,
        mode: str,
        family_request: str = "",
    ) -> Tuple[Dict[str, Any], Dict[str, Dict[str, str]]]:
        mask_map: Dict[str, Dict[str, str]] = {}

        def _mask_text(text: Any) -> str:
            masked = self.privacy.mask_for_cloud(str(text or ""), user_id=elderly_user_id)
            mask_map.update(masked.mask_map)
            return masked.masked_text

        recent_user_messages = []
        for item in list(raw.recent_messages or [])[-8:]:
            role = str(item.get("role") or "").strip().lower()
            text = str(item.get("content") or item.get("text") or "").strip()
            if role != "user" or not text or text.startswith("【家属转达】"):
                continue
            recent_user_messages.append(_mask_text(text))

        highlights = [
            {
                "tag": item.tag,
                "text": _mask_text(item.text),
                "time": item.time,
            }
            for item in analysis.highlights[:5]
        ]

        reminders = [
            {
                "task": _mask_text(item.get("medicationName") or item.get("medication_name") or item.get("task") or "提醒"),
                "time": str(item.get("reminderTime") or item.get("reminder_time") or ""),
                "frequency": str(item.get("frequency") or "once"),
            }
            for item in list(raw.recent_reminders or [])[:3]
        ]

        risk_events = [
            {
                "event_type": str(item.get("eventType") or item.get("event_type") or "risk"),
                "confidence": item.get("confidence"),
                "time": str(item.get("detectedAt") or item.get("detected_at") or ""),
            }
            for item in list(raw.recent_risk_events or [])[:3]
        ]

        facts = {
            "task_mode": mode,
            "family_request": _mask_text(family_request) if family_request else "",
            "elderly_name": _mask_text(raw.elderly_name),
            "local_summary": _mask_text(analysis.summary_text),
            "mood": {
                "primary_label": analysis.mood.primary_label,
                "secondary_labels": list(analysis.mood.secondary_labels or []),
                "risk_level": analysis.mood.risk_level,
                "text": _mask_text(analysis.mood.text),
            },
            "recent_user_messages": recent_user_messages,
            "highlights": highlights,
            "reminders": reminders,
            "risk_events": risk_events,
        }
        return facts, mask_map

    @staticmethod
    def _build_family_cloud_prompt(masked_facts: Dict[str, Any], *, mode: str) -> str:
        prompt_lines = [
            "你现在面向老人家属，不是面向老人本人。",
            "请基于下面这份端侧脱敏事实包，生成一段自然、克制、具体的中文摘要。",
            "这份事实包已经允许保留饮食偏好、想念家人、日常喜好等非敏感语义；只对姓名、地名、账号等做了脱敏。",
            "要求：",
            "- 使用保守表达，不要使用医疗诊断口吻。",
            "- 如果事实包里提到了具体食物、具体喜好、具体牵挂对象关系，请明确点出来，例如“提到想吃西瓜”“提到想女儿”。",
            "- 不要编造没有出现过的具体事实。",
            "- 不要主动建议打电话、点外卖、查餐厅、设置提醒，除非家属请求里明确要求你这样做。",
            "- 输出 2 到 4 句中文即可。",
        ]
        if mode == "digest":
            prompt_lines.append("- 当前任务更偏向“最近聊天整理”，可以比概览稍微具体一些。")
        else:
            prompt_lines.append("- 当前任务更偏向“最近近况概览”，优先概括而不是逐句复述。")
        prompt_lines.extend(
            [
                "事实包(JSON):",
                json.dumps(masked_facts, ensure_ascii=False),
            ]
        )
        return "\n".join(prompt_lines)

    @staticmethod
    def _normalize_reminder_item(item: Dict[str, Any]) -> FamilyReminderItem:
        reminder_time = str(item.get("reminderTime") or item.get("reminder_time") or "").strip()
        frequency = str(item.get("frequency") or "once").strip() or "once"
        status = "scheduled"
        dt = _parse_dt(reminder_time)
        if frequency.lower() in {"once", ""} and dt is not None and dt < datetime.now():
            status = "completed"
        return FamilyReminderItem(
            reminder_id=int(item.get("id") or item.get("reminderId") or item.get("reminder_id") or 0),
            task=str(item.get("medicationName") or item.get("medication_name") or item.get("task") or "提醒"),
            reminder_time=reminder_time,
            frequency=frequency,
            status=status,
        )

    @staticmethod
    def _normalize_risk_event(item: Dict[str, Any]) -> FamilyRiskEventItem:
        event_type = str(item.get("eventType") or item.get("event_type") or "risk")
        confidence = item.get("confidence")
        summary = "最近有一条异常事件记录。"
        if event_type == "fall":
            summary = "最近有一条摔倒相关事件记录。"
        if confidence is not None:
            summary += f" 置信度约 {round(float(confidence) * 100.0, 1)}%。"
        return FamilyRiskEventItem(
            event_id=str(item.get("id") or item.get("eventId") or event_type),
            time=str(item.get("detectedAt") or item.get("detected_at") or ""),
            event_type=event_type,
            level="attention" if not bool(item.get("confirmed")) else "low",
            summary=summary,
        )

    @staticmethod
    def _detect_intent(text: str) -> str:
        normalized = re.sub(r"\s+", "", str(text or ""))
        if not normalized:
            return "status_summary"
        if re.search(r"(帮我对老人说|跟老人说|播报一句|转达给老人|提醒老人说)", normalized):
            return "broadcast_to_elder"
        if re.search(r"(取消|删掉|删除|不用).*(提醒|闹钟|吃药)", normalized):
            return "cancel_reminder"
        if re.search(r"(有哪些|还有|查看|看看|查询|多少).*(提醒|闹钟)", normalized):
            return "list_reminders"
        if re.search(r"(提醒老人|给老人提醒|帮老人设置提醒|设置提醒)", normalized):
            return "create_reminder"
        if re.search(r"(最近聊天|最近聊了什么|看看聊天|对话记录)", normalized):
            return "chat_digest"
        return "status_summary"

    @staticmethod
    def _extract_broadcast_text(text: str) -> str:
        normalized = str(text or "").strip()
        patterns = [
            r"(?:帮我对老人说|跟老人说|转达给老人|播报一句|提醒老人说)[，,:： ]*(.+)$",
            r"(?:对老人说)[，,:： ]*(.+)$",
        ]
        for pattern in patterns:
            match = re.search(pattern, normalized)
            if match:
                content = match.group(1).strip("。！？!?,， ")
                if content:
                    return content
        return normalized

    def _tool_proxy_for_user(self, user_id: int) -> ToolProxy:
        base_bridge = self.bridge
        user_bridge = JavaToolBridge(
            JavaBridgeConfig(
                base_url=base_bridge.config.base_url,
                user_id=int(user_id),
                session_id=base_bridge.config.session_id,
                source=base_bridge.config.source,
                timeout_s=base_bridge.config.timeout_s,
                auto_create_session=base_bridge.config.auto_create_session,
            )
        )
        return ToolProxy(bridge=user_bridge)

    @staticmethod
    def _highlight_to_dict(item: FamilyChatHighlight) -> Dict[str, Any]:
        return {
            "time": item.time,
            "role": item.role,
            "text": item.text,
            "tag": item.tag,
        }

    @staticmethod
    def _mood_to_dict(item: FamilyMoodAssessment) -> Dict[str, Any]:
        return {
            "primary_label": item.primary_label,
            "secondary_labels": list(item.secondary_labels or []),
            "risk_level": item.risk_level,
            "text": item.text,
            "evidence": list(item.evidence or []),
        }
