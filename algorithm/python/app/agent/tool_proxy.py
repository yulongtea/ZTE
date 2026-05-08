from __future__ import annotations

import os
import re
import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, Optional

from app.integration.event_bridge import JavaBridgeConfig, JavaToolBridge


class ToolProxy:
    def __init__(self, bridge: Optional[JavaToolBridge] = None) -> None:
        if bridge is not None:
            self.bridge = bridge
            return
        self.bridge = JavaToolBridge(
            JavaBridgeConfig(
                base_url=os.getenv("JAVA_BASE_URL", "http://127.0.0.1:8081"),
                user_id=int(os.getenv("AGENT_USER_ID", "1") or "1"),
                source="python_agent_core",
                timeout_s=float(os.getenv("AGENT_JAVA_TIMEOUT_S", "6") or "6"),
            )
        )

    def execute(self, tool_name: str, args: Dict[str, Any], *, session_id: Optional[int] = None) -> Dict[str, Any]:
        normalized_args = dict(args or {})
        if tool_name == "query_record":
            return self._execute_query_record(normalized_args)
        if tool_name == "cancel_reminder":
            return self._execute_cancel_reminder(normalized_args)
        if tool_name == "list_reminders":
            return self._execute_list_reminders(normalized_args)
        if tool_name == "phone_call":
            normalized_args = self._resolve_contact_args(normalized_args)
        return self.bridge.execute_tool(
            tool_name,
            normalized_args,
            request_id=str(uuid.uuid4()),
            source="python_agent_core",
            session_id=session_id,
        )

    def summarize_tool_result(self, tool_name: str, response: Dict[str, Any]) -> str:
        if response.get("status") != "succeeded" or not response.get("result"):
            err = response.get("error") or {}
            message = err.get("errorMessage") or "工具执行失败。"
            return str(message)

        if tool_name == "query_weather":
            return self._summarize_weather(response.get("result") or {})
        if tool_name == "query_record":
            return self._summarize_query_record(response.get("result") or {})
        if tool_name == "set_reminder":
            return self._summarize_reminder(response.get("result") or {})
        if tool_name == "cancel_reminder":
            return self._summarize_cancel_reminder(response.get("result") or {})
        if tool_name == "list_reminders":
            return self._summarize_list_reminders(response.get("result") or {})
        if tool_name == "phone_call":
            return self._summarize_phone_call(response.get("result") or {})
        if tool_name == "ha_device_action":
            return "好的，设备动作已经执行。"
        return "好的，已经处理完成。"

    def _resolve_contact_args(self, args: Dict[str, Any]) -> Dict[str, Any]:
        if args.get("contactName") and args.get("contactPhone"):
            return args
        relationship = str(args.get("relationship") or "").strip()
        contacts = self.bridge.list_emergency_contacts()
        if not contacts:
            return args
        if relationship:
            for item in contacts:
                if str(item.get("relationship") or "").strip().lower() == relationship.lower():
                    return {
                        "contactName": item.get("contactName") or item.get("contact_name") or "",
                        "contactPhone": item.get("contactPhone") or item.get("contact_phone") or "",
                        "relationship": item.get("relationship") or relationship,
                    }
        primary = contacts[0]
        return {
            "contactName": primary.get("contactName") or primary.get("contact_name") or "",
            "contactPhone": primary.get("contactPhone") or primary.get("contact_phone") or "",
            "relationship": primary.get("relationship") or relationship,
        }

    def _execute_query_record(self, args: Dict[str, Any]) -> Dict[str, Any]:
        record_type = str(args.get("recordType") or "").strip().lower()
        days = int(args.get("days") or 0) if args.get("days") else 0
        limit = int(args.get("limit") or 5)
        limit = max(1, min(limit, 20))

        records = self.bridge.list_health_records(record_type=record_type)
        filtered = self._filter_records(records, days=days, limit=limit)
        label = self._record_type_label(record_type) if record_type else self._infer_mixed_label(filtered)
        summary = self._summarize_health_records(filtered, record_type=record_type)
        result = {
            "recordType": record_type,
            "recordTypeLabel": label,
            "days": days,
            "limit": limit,
            "count": len(filtered),
            "records": filtered,
            "summary": summary,
        }
        return {
            "status": "succeeded",
            "result": result,
            "error": None,
        }

    def _execute_list_reminders(self, args: Dict[str, Any]) -> Dict[str, Any]:
        task = str(args.get("task") or "").strip()
        reminder_time = str(args.get("reminderTime") or "").strip()
        reminders = self.bridge.list_reminders()
        filtered = self._match_reminders(reminders, task=task, reminder_time=reminder_time, exact=False)
        filtered.sort(key=lambda item: int(item.get("id") or item.get("reminderId") or 0), reverse=True)
        return {
            "status": "succeeded",
            "result": {
                "count": len(filtered),
                "items": filtered[:20],
                "task": task,
                "reminderTime": reminder_time,
            },
            "error": None,
        }

    def _execute_cancel_reminder(self, args: Dict[str, Any]) -> Dict[str, Any]:
        reminder_id = int(args.get("reminderId") or args.get("reminder_id") or 0)
        task = str(args.get("task") or "").strip()
        reminder_time = str(args.get("reminderTime") or "").strip()
        cancel_all = bool(args.get("cancelAll"))
        reminders = self.bridge.list_reminders()
        matched = self._resolve_reminder_matches(
            reminders,
            reminder_id=reminder_id,
            task=task,
            reminder_time=reminder_time,
            cancel_all=cancel_all,
        )
        if not matched:
            return {
                "status": "succeeded",
                "result": {
                    "count": 0,
                    "removed": [],
                    "task": task,
                    "reminderTime": reminder_time,
                    "cancelAll": cancel_all,
                },
                "error": None,
            }

        removed: list[Dict[str, Any]] = []
        failed: list[Dict[str, Any]] = []
        for reminder in matched:
            rid = int(reminder.get("id") or reminder.get("reminderId") or 0)
            try:
                self.bridge.delete_reminder(rid)
                removed.append(
                    {
                        "reminderId": rid,
                        "task": reminder.get("medicationName") or reminder.get("medication_name") or reminder.get("task") or "提醒",
                        "reminderTime": reminder.get("reminderTime") or reminder.get("reminder_time") or "",
                        "frequency": reminder.get("frequency") or "once",
                    }
                )
            except Exception as exc:
                failed.append({"reminderId": rid, "message": str(exc)})
        return {
            "status": "succeeded" if removed else "failed",
            "result": {
                "count": len(removed),
                "removed": removed,
                "failed": failed,
                "task": task,
                "reminderTime": reminder_time,
                "cancelAll": cancel_all,
            },
            "error": None if removed else {"errorMessage": "没有成功取消任何提醒。"},
        }

    @staticmethod
    def _summarize_weather(result: Dict[str, Any]) -> str:
        city = result.get("city") or result.get("name") or ""
        country = result.get("country") or ""
        forecast = result.get("forecast", {})
        dates = forecast.get("dates", [])
        t_max = forecast.get("temperature_max_c", [])
        t_min = forecast.get("temperature_min_c", [])
        precip = forecast.get("precipitation_probability_pct", [])
        codes = forecast.get("weather_code", []) or forecast.get("weather_codes", [])
        if not dates:
            return f"{city}天气查询完成，但没有返回详细预报。"
        lines = [f"{city}{f'（{country}）' if country else ''}天气："]
        for idx, day in enumerate(dates[:2]):
            hi = t_max[idx] if idx < len(t_max) else "?"
            lo = t_min[idx] if idx < len(t_min) else "?"
            pp = precip[idx] if idx < len(precip) else "?"
            code = codes[idx] if idx < len(codes) else None
            desc = ToolProxy._weather_code_to_text(code)
            try:
                hi_text = f"{float(hi):.0f}"
            except Exception:
                hi_text = str(hi)
            try:
                lo_text = f"{float(lo):.0f}"
            except Exception:
                lo_text = str(lo)
            try:
                pp_text = f"{float(pp):.0f}"
            except Exception:
                pp_text = str(pp)
            if idx == 0:
                prefix = "今天"
            elif idx == 1:
                prefix = "明天"
            else:
                prefix = str(day)
            sentence = f"{prefix}{'，' + desc if desc else ''}，气温 {lo_text} 到 {hi_text} 度，降水概率 {pp_text}%。"
            lines.append(sentence)
        return "".join(lines)

    @staticmethod
    def _weather_code_to_text(code: Any) -> str:
        try:
            value = int(code)
        except Exception:
            return ""
        mapping = {
            0: "晴",
            1: "基本晴朗",
            2: "多云",
            3: "阴天",
            45: "有雾",
            48: "有雾并伴有霜",
            51: "小毛毛雨",
            53: "毛毛雨",
            55: "较强毛毛雨",
            56: "冻毛毛雨",
            57: "较强冻毛毛雨",
            61: "小雨",
            63: "中雨",
            65: "大雨",
            66: "冻雨",
            67: "较强冻雨",
            71: "小雪",
            73: "中雪",
            75: "大雪",
            77: "冰粒",
            80: "阵雨",
            81: "较强阵雨",
            82: "强阵雨",
            85: "阵雪",
            86: "较强阵雪",
            95: "雷阵雨",
            96: "雷阵雨并伴有小冰雹",
            99: "强雷阵雨并伴有冰雹",
        }
        return mapping.get(value, "")

    @staticmethod
    def _summarize_query_record(result: Dict[str, Any]) -> str:
        summary = result.get("summary") or {}
        if summary.get("text"):
            return str(summary.get("text"))
        record_type_label = result.get("recordTypeLabel") or "健康记录"
        count = int(result.get("count") or 0)
        if count <= 0:
            return f"我这边暂时没有查到{record_type_label}的本地记录。"
        return f"我查到了 {count} 条{record_type_label}相关记录。"

    @staticmethod
    def _summarize_reminder(result: Dict[str, Any]) -> str:
        task = result.get("task") or "提醒"
        reminder_time = result.get("reminderTime") or result.get("reminder_time") or ""
        frequency = str(result.get("frequency") or "").strip().lower()
        suffix = {
            "once": "",
            "daily": "，频率为每日",
            "weekly": "，频率为每周",
            "每日": "，频率为每日",
            "每天": "，频率为每日",
            "每周": "，频率为每周",
            "每星期": "，频率为每周",
        }.get(frequency, f"，频率为 {frequency}" if frequency else "")
        return f"好的，我已经记下了。到 {reminder_time} 的时候，我会提醒您“{task}”{suffix}。"

    @staticmethod
    def _summarize_cancel_reminder(result: Dict[str, Any]) -> str:
        removed = list(result.get("removed") or [])
        if not removed:
            task = str(result.get("task") or "").strip()
            reminder_time = str(result.get("reminderTime") or "").strip()
            if task and reminder_time:
                return f"我这边暂时没有找到 {reminder_time} 的“{task}”提醒。"
            if task:
                return f"我这边暂时没有找到“{task}”相关的提醒。"
            return "我这边暂时没有找到需要取消的提醒。"
        if len(removed) == 1:
            item = removed[0]
            task = item.get("task") or "提醒"
            reminder_time = item.get("reminderTime") or ""
            time_text = f"{reminder_time} 的" if reminder_time else ""
            return f"好的，{time_text}“{task}”提醒我已经帮您取消了。"
        names = "，".join(
            f"“{item.get('task') or '提醒'}”" for item in removed[:3]
        )
        suffix = "等提醒" if len(removed) > 3 else "提醒"
        return f"好的，我已经帮您取消了 {len(removed)} 条提醒，包括 {names}{suffix}。"

    @staticmethod
    def _summarize_list_reminders(result: Dict[str, Any]) -> str:
        items = list(result.get("items") or [])
        if not items:
            return "您现在没有待执行的提醒任务。"
        preview = []
        for item in items[:3]:
            task = item.get("medicationName") or item.get("medication_name") or item.get("task") or "提醒"
            reminder_time = item.get("reminderTime") or item.get("reminder_time") or ""
            preview.append(f"{reminder_time} 的“{task}”" if reminder_time else f"“{task}”")
        suffix = "，其余我也已经帮您记着了。" if len(items) > 3 else "。"
        return f"您现在一共有 {len(items)} 条提醒，包括 " + "、".join(preview) + suffix

    @staticmethod
    def _summarize_phone_call(result: Dict[str, Any]) -> str:
        contact_name = result.get("contactName") or "联系人"
        return result.get("message") or f"好的，正在为您联系{contact_name}。"

    @staticmethod
    def _filter_records(records: list[Dict[str, Any]], *, days: int, limit: int) -> list[Dict[str, Any]]:
        cutoff = None
        if days > 0:
            cutoff = datetime.now() - timedelta(days=days)
        filtered: list[tuple[datetime, Dict[str, Any]]] = []
        for item in records:
            recorded_at = ToolProxy._parse_datetime(item.get("recordedAt") or item.get("recorded_at"))
            if cutoff is not None and recorded_at is not None and recorded_at < cutoff:
                continue
            filtered.append((recorded_at or datetime.min, dict(item)))
        filtered.sort(key=lambda pair: pair[0], reverse=True)
        return [item for _, item in filtered[:limit]]

    @staticmethod
    def _parse_datetime(value: Any) -> Optional[datetime]:
        text = str(value or "").strip()
        if not text:
            return None
        normalized = text.replace(" ", "T")
        try:
            return datetime.fromisoformat(normalized)
        except Exception:
            return None

    @staticmethod
    def _record_type_label(record_type: str) -> str:
        return {
            "blood_pressure": "血压",
            "blood_sugar": "血糖",
            "heart_rate": "心率",
            "temperature": "体温",
        }.get(str(record_type or "").lower(), "健康记录")

    def _infer_mixed_label(self, records: list[Dict[str, Any]]) -> str:
        types = {str(item.get("dataType") or item.get("data_type") or "").lower() for item in records}
        if len(types) == 1 and types:
            return self._record_type_label(next(iter(types)))
        return "健康记录"

    @staticmethod
    def _normalize_reminder_text(value: Any) -> str:
        return re.sub(r"\s+", "", str(value or "")).strip().lower()

    def _match_reminders(
        self,
        reminders: list[Dict[str, Any]],
        *,
        task: str = "",
        reminder_time: str = "",
        exact: bool = False,
    ) -> list[Dict[str, Any]]:
        norm_task = self._normalize_reminder_text(task)
        norm_time = self._normalize_reminder_text(reminder_time)
        matched: list[Dict[str, Any]] = []
        for item in reminders:
            item_task = self._normalize_reminder_text(
                item.get("medicationName") or item.get("medication_name") or item.get("task") or ""
            )
            item_time = self._normalize_reminder_text(item.get("reminderTime") or item.get("reminder_time") or "")
            task_ok = True
            time_ok = True
            if norm_task:
                task_ok = item_task == norm_task if exact else (norm_task in item_task or item_task in norm_task)
            if norm_time:
                time_ok = item_time == norm_time if exact else (norm_time in item_time or item_time in norm_time)
            if task_ok and time_ok:
                matched.append(item)
        return matched

    def _resolve_reminder_matches(
        self,
        reminders: list[Dict[str, Any]],
        *,
        reminder_id: int,
        task: str,
        reminder_time: str,
        cancel_all: bool,
    ) -> list[Dict[str, Any]]:
        if reminder_id > 0:
            return [
                item
                for item in reminders
                if int(item.get("id") or item.get("reminderId") or 0) == reminder_id
            ]
        if cancel_all:
            return list(reminders)

        matched = self._match_reminders(reminders, task=task, reminder_time=reminder_time, exact=False)
        if matched:
            return matched

        if task or reminder_time:
            return []

        if not reminders:
            return []
        ordered = sorted(reminders, key=lambda item: int(item.get("id") or item.get("reminderId") or 0), reverse=True)
        return ordered[:1]

    def _summarize_health_records(self, records: list[Dict[str, Any]], *, record_type: str) -> Dict[str, Any]:
        if not records:
            label = self._record_type_label(record_type) if record_type else "健康记录"
            return {
                "text": f"我这边暂时没有查到{label}的本地记录。",
                "latest_value": "",
                "latest_time": "",
            }

        label = self._record_type_label(record_type or str(records[0].get("dataType") or records[0].get("data_type") or ""))
        latest = records[0]
        latest_value = str(latest.get("dataValue") or latest.get("data_value") or "").strip()
        latest_time = str(latest.get("recordedAt") or latest.get("recorded_at") or "").strip()
        count = len(records)
        trend_text = self._build_trend_text(records, record_type=record_type)
        lead = f"我查到最近 {count} 条{label}记录。最新一条是 {latest_value}"
        if latest_time:
            lead += f"（记录时间 {latest_time}）"
        text = lead + "。" + trend_text if trend_text else lead + "。"
        return {
            "text": text,
            "latest_value": latest_value,
            "latest_time": latest_time,
            "count": count,
        }

    def _build_trend_text(self, records: list[Dict[str, Any]], *, record_type: str) -> str:
        effective_type = str(record_type or records[0].get("dataType") or records[0].get("data_type") or "").lower()
        values = [str(item.get("dataValue") or item.get("data_value") or "").strip() for item in records]
        if effective_type == "blood_pressure":
            systolics: list[int] = []
            diastolics: list[int] = []
            for value in values:
                match = re.search(r"(\d{2,3})\s*/\s*(\d{2,3})", value)
                if match:
                    systolics.append(int(match.group(1)))
                    diastolics.append(int(match.group(2)))
            if systolics and diastolics:
                avg_sys = round(sum(systolics) / len(systolics))
                avg_dia = round(sum(diastolics) / len(diastolics))
                return f"这几次平均大约在 {avg_sys}/{avg_dia} mmHg，整体趋势可继续结合医生建议观察。"
            return ""
        if effective_type in {"blood_sugar", "heart_rate", "temperature"}:
            numbers: list[float] = []
            for value in values:
                match = re.search(r"(\d+(?:\.\d+)?)", value)
                if match:
                    numbers.append(float(match.group(1)))
            if numbers:
                min_v = min(numbers)
                max_v = max(numbers)
                unit = {
                    "blood_sugar": "mmol/L",
                    "heart_rate": "次/分",
                    "temperature": "°C",
                }.get(effective_type, "")
                return f"最近波动大约在 {min_v:g} 到 {max_v:g}{unit} 之间。"
        if len(values) >= 2:
            return f"最近几条分别是：{'；'.join(values[:3])}。"
        return ""
