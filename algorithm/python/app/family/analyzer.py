from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from .schemas import FamilyChatHighlight, FamilyMoodAssessment, FamilyRawContext


def _parse_dt(value: Any) -> Optional[datetime]:
    text = str(value or "").strip()
    if not text:
        return None
    normalized = text.replace(" ", "T")
    try:
        return datetime.fromisoformat(normalized)
    except Exception:
        return None


def _normalize_text(value: Any) -> str:
    return re.sub(r"\s+", "", str(value or "")).strip()


@dataclass
class FamilyConversationAnalysis:
    summary_text: str
    mood: FamilyMoodAssessment
    highlights: List[FamilyChatHighlight]
    stats: Dict[str, int]
    evidence: List[str]


class FamilyConversationAnalyzer:
    _FOOD_TERMS: Tuple[str, ...] = (
        "西瓜", "苹果", "香蕉", "橙子", "梨", "葡萄", "草莓", "桃子", "芒果",
        "回锅肉", "红烧肉", "饺子", "包子", "米饭", "面条", "馄饨", "粥", "牛奶", "豆浆",
    )
    _TAG_RULES: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
        ("emotion_family", ("想女儿", "想儿子", "想家", "想老伴", "想家里", "想家人")),
        ("sleep_issue", ("没睡好", "睡不好", "睡不着", "睡得不沉", "失眠", "昨晚没睡好")),
        ("physical_discomfort", ("头晕", "胸闷", "难受", "不舒服", "头痛", "肚子痛", "疼")),
        ("loneliness", ("孤单", "孤独", "无聊", "一个人", "没人说话", "寂寞")),
        ("medication", ("吃药", "降压药", "阿司匹林", "头孢", "布洛芬", "提醒")),
        ("food_preference", ("西瓜", "苹果", "回锅肉", "味道", "水果")),
        ("positive_engagement", ("挺好", "还行", "不错", "谢谢", "开心", "高兴", "好一些")),
    )

    def analyze(self, raw: FamilyRawContext) -> FamilyConversationAnalysis:
        messages = list(raw.recent_messages or [])
        highlights: List[FamilyChatHighlight] = []
        stats: Counter[str] = Counter()
        evidence: List[str] = []

        for item in messages:
            role = str(item.get("role") or "").strip().lower()
            text = str(item.get("content") or item.get("text") or "").strip()
            if not text or len(text) < 2:
                continue
            if text.startswith("【家属转达】"):
                continue
            tag = self._classify_message_tag(text)
            if role == "user" and tag:
                stats[tag] += 1
                if len(highlights) < 5:
                    created_at = str(item.get("createdAt") or item.get("created_at") or "")
                    highlights.append(
                        FamilyChatHighlight(
                            time=created_at,
                            role="elderly",
                            text=text,
                            tag=tag,
                        )
                    )
                if len(evidence) < 3:
                    short_time = self._display_time(item.get("createdAt") or item.get("created_at"))
                    evidence.append(f"{short_time} 提到“{text[:32]}”")
            elif role == "user":
                stats["daily_chat"] += 1

        mood = self._build_mood(stats, evidence)
        summary_text = self._build_summary(raw, stats, mood, highlights)
        return FamilyConversationAnalysis(
            summary_text=summary_text,
            mood=mood,
            highlights=highlights,
            stats=dict(stats),
            evidence=evidence,
        )

    def _classify_message_tag(self, text: str) -> str:
        normalized = _normalize_text(text)
        if self._extract_food_terms(normalized) and (
            re.search(r"(想吃|想喝|怀念|怀恋|嘴馋|馋|喜欢|爱吃|味道|冰冰的|沙沙的)", normalized)
            or any(term in normalized for term in self._FOOD_TERMS)
        ):
            return "food_preference"
        for tag, aliases in self._TAG_RULES:
            if any(token in normalized for token in aliases):
                return tag
        return ""

    def _build_mood(self, stats: Counter[str], evidence: List[str]) -> FamilyMoodAssessment:
        secondary: List[str] = []
        risk_level = "low"

        if stats["loneliness"] >= 2 or (
            stats["loneliness"] >= 1 and (stats["sleep_issue"] >= 1 or stats["emotion_family"] >= 1)
        ):
            primary = "需关注持续负面表达"
            risk_level = "attention"
        elif stats["loneliness"] >= 1:
            primary = "轻微情绪低落倾向"
        elif stats["emotion_family"] >= 1:
            primary = "轻微思念家人"
        elif stats["sleep_issue"] >= 1:
            primary = "轻微睡眠困扰表达"
        else:
            primary = "整体平稳"

        if primary != "轻微思念家人" and stats["emotion_family"] >= 1:
            secondary.append("轻微思念家人")
        if primary != "轻微睡眠困扰表达" and stats["sleep_issue"] >= 1:
            secondary.append("轻微睡眠困扰表达")
        if primary != "轻微情绪低落倾向" and stats["loneliness"] >= 1:
            secondary.append("轻微情绪低落倾向")
        if stats["food_preference"] >= 1:
            secondary.append("最近有明确饮食偏好表达")

        secondary = secondary[:2]
        text = self._mood_description(primary, secondary, risk_level)
        return FamilyMoodAssessment(
            primary_label=primary,
            secondary_labels=secondary,
            risk_level=risk_level,
            text=text,
            evidence=evidence[:3],
        )

    @staticmethod
    def _mood_description(primary: str, secondary: List[str], risk_level: str) -> str:
        if primary == "整体平稳":
            if secondary:
                return "最近整体情绪比较平稳，同时有少量关于家人或睡眠的表达，但还没有看到持续升级。"
            return "最近聊天以日常交流为主，暂时没有看到明显持续升级的负面表达。"
        if primary == "轻微思念家人":
            return "最近聊天里出现了想家或想念家人的表达，目前看更像轻微情绪波动，整体仍然平稳。"
        if primary == "轻微睡眠困扰表达":
            return "最近对话里提到过睡眠不太好，建议家属后续留意作息和休息情况。"
        if primary == "轻微情绪低落倾向":
            return "最近有轻微孤单、无聊或情绪偏低的表达，建议继续留意近期交流状态。"
        if risk_level == "attention":
            return "最近连续出现了多次偏负面的情绪表达，虽然还不属于明确风险，但值得持续关注。"
        return "最近有一些需要留意的情绪表达，建议继续观察。"

    def _build_summary(
        self,
        raw: FamilyRawContext,
        stats: Counter[str],
        mood: FamilyMoodAssessment,
        highlights: List[FamilyChatHighlight],
    ) -> str:
        parts: List[str] = []
        if stats["daily_chat"] or highlights:
            parts.append("最近两天聊天以日常交流为主")
        food_notes = self._food_preference_notes(highlights)
        if food_notes:
            parts.append(food_notes)
        if raw.recent_reminders:
            completed = sum(1 for item in raw.recent_reminders if self._guess_reminder_status(item) == "completed")
            if completed > 0:
                parts.append(f"期间有 {completed} 条提醒已经完成")
        if mood.primary_label == "整体平稳":
            parts.append("整体状态比较平稳")
        elif mood.primary_label == "轻微思念家人":
            parts.append("聊天里提到过一点想家")
        elif mood.primary_label == "轻微睡眠困扰表达":
            parts.append("对话里提到过睡眠不太好")
        elif mood.primary_label == "轻微情绪低落倾向":
            parts.append("出现过轻微孤单或情绪偏低的表达")
        else:
            parts.append("最近有一些持续的负面表达需要关注")
        if raw.recent_risk_events:
            parts.append("同时系统侧保留了最近的风险事件记录")
        if not parts:
            return "最近没有采集到足够多的有效聊天内容，暂时还不能形成稳定近况判断。"
        return "，".join(parts) + "。"

    @staticmethod
    def _food_preference_notes(highlights: List[FamilyChatHighlight]) -> str:
        foods: List[str] = []
        quotes: List[str] = []
        for item in highlights:
            if item.tag != "food_preference":
                continue
            text = str(item.text or "").strip()
            if not text:
                continue
            for term in FamilyConversationAnalyzer._extract_food_terms(text):
                if term not in foods:
                    foods.append(term)
            if text not in quotes and any(term in text for term in FamilyConversationAnalyzer._FOOD_TERMS):
                quotes.append(text)

        if not foods and not quotes:
            return ""
        food_text = "、".join(foods[:4])
        if food_text:
            return f"还提到过近期想吃或怀念的食物，像 {food_text}"
        preview = "；".join(quotes[:2])
        return f"还提到过近期想吃或怀念的食物，比如“{preview}”"

    @classmethod
    def _extract_food_terms(cls, text: str) -> List[str]:
        normalized = _normalize_text(text)
        return [term for term in cls._FOOD_TERMS if term in normalized]

    @staticmethod
    def _guess_reminder_status(item: Dict[str, Any]) -> str:
        reminder_time = str(item.get("reminderTime") or item.get("reminder_time") or "").strip()
        if not reminder_time:
            return "scheduled"
        dt = _parse_dt(reminder_time)
        if dt is not None and dt < datetime.now():
            return "completed"
        return "scheduled"

    @staticmethod
    def _display_time(value: Any) -> str:
        dt = _parse_dt(value)
        if dt is None:
            return "最近"
        return dt.strftime("%m-%d %H:%M")
