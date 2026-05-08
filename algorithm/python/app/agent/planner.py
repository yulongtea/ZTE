from __future__ import annotations

import re
from typing import Optional

from app.intent.local_rules import HOME_CONTROL_INTENTS, extract_slots
from app.agent.schemas import AgentRequest, PlanResult


CITY_HINTS = [
    "北京", "上海", "广州", "深圳", "成都", "武汉", "杭州", "南京", "重庆", "天津",
    "苏州", "长沙", "郑州", "青岛", "沈阳", "宁波", "昆明", "大连", "厦门", "福州",
    "合肥", "济南", "佛山", "西安", "内江",
]


class TaskPlanner:
    def plan(self, request: AgentRequest) -> PlanResult:
        text = str(request.text or "").strip()
        label = request.intent.label_name
        fine_intent = str(request.fine_intent or "").strip()
        slots = dict(request.slots or {})

        if self._looks_like_reminder_cancel(text):
            reminder_slots = extract_slots(text, "set_medication")
            cancel_args: dict[str, object] = {}
            if reminder_slots.get("task"):
                cancel_args["task"] = str(reminder_slots.get("task") or "").strip()
            if reminder_slots.get("reminderTime"):
                cancel_args["reminderTime"] = str(reminder_slots.get("reminderTime") or "").strip()
            if any(token in text for token in ["全部", "所有", "都取消", "都删掉"]):
                cancel_args["cancelAll"] = True
            return PlanResult(
                mode="local_tool",
                reason="提醒取消优先由端侧直接完成，避免无意义上云",
                tool_name="cancel_reminder",
                tool_args=cancel_args,
            )

        if self._looks_like_reminder_list(text):
            reminder_slots = extract_slots(text, "set_medication")
            list_args: dict[str, object] = {}
            if reminder_slots.get("task"):
                list_args["task"] = str(reminder_slots.get("task") or "").strip()
            if reminder_slots.get("reminderTime"):
                list_args["reminderTime"] = str(reminder_slots.get("reminderTime") or "").strip()
            return PlanResult(
                mode="local_tool",
                reason="提醒管理查询直接读取本地提醒列表",
                tool_name="list_reminders",
                tool_args=list_args,
            )

        if fine_intent in HOME_CONTROL_INTENTS:
            ha_args = self._map_home_intent_to_ha_args(fine_intent, slots)
            if ha_args is not None:
                return PlanResult(
                    mode="local_tool",
                    reason=f"高置信家庭设备控制由端侧直接调用 {fine_intent}",
                    tool_name="ha_device_action",
                    tool_args=ha_args,
                )

        if fine_intent == "set_medication":
            reminder_time = str(slots.get("reminderTime") or "").strip()
            relative_minutes = slots.get("minutes")
            task = str(slots.get("task") or "吃药").strip()
            frequency = str(slots.get("frequency") or "once").strip() or "once"
            if reminder_time:
                return PlanResult(
                    mode="local_tool",
                    reason="提醒类任务由端侧直接创建",
                    tool_name="set_reminder",
                    tool_args={
                        "task": task,
                        "reminderTime": reminder_time,
                        "frequency": frequency,
                    },
                )
            if relative_minutes is not None:
                return PlanResult(
                    mode="local_tool",
                    reason="相对时间提醒由端侧直接创建",
                    tool_name="set_reminder",
                    tool_args={
                        "task": task,
                        "minutes": int(relative_minutes),
                        "frequency": frequency,
                    },
                )

        if fine_intent == "query_record":
            return PlanResult(
                mode="local_tool",
                reason="健康记录查询优先走本地结构化数据接口",
                tool_name="query_record",
                tool_args={
                    "recordType": str(slots.get("recordType") or "").strip(),
                    "days": int(slots.get("days") or 0) if slots.get("days") else None,
                    "limit": int(slots.get("limit") or 5),
                },
            )

        if fine_intent == "emergency_call":
            relationship = self._extract_relationship(text)
            return PlanResult(
                mode="local_tool",
                reason="联系人联络优先本地工具闭环",
                tool_name="phone_call",
                tool_args={"relationship": relationship} if relationship else {},
            )

        city = self._extract_weather_city(text)
        if label == "查询天气" or "天气" in text:
            if city:
                return PlanResult(
                    mode="local_tool_then_cloud_reply",
                    reason="明确城市天气查询先由端侧调用工具，再把结果交给云端组织最终答复",
                    tool_name="query_weather",
                    tool_args={"city": city, "days": 1},
                )
            return PlanResult(
                mode="cloud_reasoning",
                reason="天气查询缺少明确城市，交由云端生成澄清或解释",
                needs_cloud=True,
                needs_rag=True,
            )

        if label == "紧急求助" and request.route.local_reply:
            return PlanResult(mode="local_reply", reason=request.route.reason)

        if label in {"健康/设备管理", "健康管理", "设备管理"}:
            return PlanResult(
                mode="cloud_reasoning",
                reason="健康/设备粗分类仅用于本地优先判定；未命中具体本地任务时转云端补理解与生成",
                needs_cloud=True,
                needs_rag=self._looks_like_knowledge_query(text),
            )

        if self._looks_like_knowledge_query(text):
            return PlanResult(
                mode="local_rag_or_cloud",
                reason="知识型或复杂问答先走本地 RAG，再按策略决定是否上云",
                needs_cloud=request.route.needs_cloud,
                needs_rag=True,
            )

        if request.route.needs_cloud:
            return PlanResult(
                mode="cloud_reasoning",
                reason=request.route.reason,
                needs_cloud=True,
                needs_rag=True,
            )

        return PlanResult(
            mode="cloud_reasoning",
            reason=f"{request.route.reason}；当前未命中确定性本地任务，转云端生成更自然且更完整的回复",
            needs_cloud=True,
            needs_rag=self._looks_like_knowledge_query(text),
        )

    @staticmethod
    def _extract_weather_city(text: str) -> Optional[str]:
        for city in CITY_HINTS:
            if city in text:
                return city
        match = re.search(r"([\u4e00-\u9fff]{2,8})(?:今天天气|明天天气|后天天气|天气)", text)
        if match:
            candidate = match.group(1)
            candidate = re.sub(r"^(帮我|查一下|看看|小智|请问)", "", candidate)
            if candidate and candidate not in {"今天", "明天", "后天"}:
                return candidate[-4:]
        return None

    @staticmethod
    def _looks_like_knowledge_query(text: str) -> bool:
        return any(token in text for token in ["怎么", "为什么", "什么", "如何", "能不能", "可以不", "建议", "注意"])

    @staticmethod
    def _extract_relationship(text: str) -> Optional[str]:
        mapping = {
            "女儿": "daughter",
            "儿子": "son",
            "老伴": "spouse",
            "爱人": "spouse",
            "妻子": "spouse",
            "丈夫": "spouse",
            "家属": "family",
            "联系人": "emergency",
        }
        for token, relation in mapping.items():
            if token in text:
                return relation
        return None

    @staticmethod
    def _looks_like_reminder_cancel(text: str) -> bool:
        normalized = re.sub(r"\s+", "", str(text or ""))
        if not normalized:
            return False
        cancel_cue = re.search(r"(取消|删除|删掉|不用|不需要|别再|停止)", normalized)
        reminder_cue = re.search(r"(提醒|闹钟|吃药)", normalized)
        return bool(cancel_cue and reminder_cue)

    @staticmethod
    def _looks_like_reminder_list(text: str) -> bool:
        normalized = re.sub(r"\s+", "", str(text or ""))
        if not normalized:
            return False
        reminder_cue = re.search(r"(提醒|闹钟|吃药)", normalized)
        list_cue = re.search(r"(有哪些|还有|查看|看看|查询|列出|多少|几个)", normalized)
        return bool(reminder_cue and list_cue)

    @staticmethod
    def _normalize_home_location(location: str) -> str:
        return {
            "客厅": "living_room",
            "卧室": "bedroom",
            "厨房": "kitchen",
            "卫生间": "bathroom",
            "阳台": "balcony",
            "书房": "study",
        }.get(location, "living_room")

    def _map_home_intent_to_ha_args(self, intent: str, slots: dict) -> Optional[dict]:
        location = self._normalize_home_location(str(slots.get("location") or "客厅"))
        action = str(slots.get("action") or "打开")

        if intent == "turn_on_light":
            return {
                "domain": "light",
                "service": "turn_on" if action != "关闭" else "turn_off",
                "targetEntityId": f"light.{location}",
            }
        if intent == "open_curtain":
            return {
                "domain": "cover",
                "service": "open_cover" if action != "关闭" else "close_cover",
                "targetEntityId": f"cover.{location}_curtain",
            }
        if intent == "adjust_ac":
            if action == "关闭":
                return {
                    "domain": "climate",
                    "service": "turn_off",
                    "targetEntityId": "climate.living_room_ac",
                }
            return {
                "domain": "climate",
                "service": "set_temperature",
                "targetEntityId": "climate.living_room_ac",
                "serviceData": {
                    "temperature": int(slots.get("temperature") or 26),
                    "hvac_mode": str(slots.get("mode") or "cool"),
                },
            }
        if intent == "control_tv":
            return {
                "domain": "media_player",
                "service": "turn_on" if action != "关闭" else "turn_off",
                "targetEntityId": "media_player.living_room_tv",
            }
        if intent == "play_music":
            if action == "关闭":
                return {
                    "domain": "media_player",
                    "service": "media_stop",
                    "targetEntityId": "media_player.living_room_speaker",
                }
            return {
                "domain": "media_player",
                "service": "play_media",
                "targetEntityId": "media_player.living_room_speaker",
                "serviceData": {
                    "media_content_type": "music",
                    "media_content_id": str(slots.get("genre") or slots.get("song") or "轻音乐"),
                },
            }
        return None
