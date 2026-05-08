from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class FamilyRawContext:
    elderly_user_id: int
    elderly_name: str
    recent_messages: List[Dict[str, Any]]
    recent_reminders: List[Dict[str, Any]]
    recent_risk_events: List[Dict[str, Any]]
    recent_health_records: List[Dict[str, Any]]
    collected_at: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FamilyChatHighlight:
    time: str
    role: str
    text: str
    tag: str


@dataclass
class FamilyMoodAssessment:
    primary_label: str
    secondary_labels: List[str] = field(default_factory=list)
    risk_level: str = "low"
    text: str = ""
    evidence: List[str] = field(default_factory=list)


@dataclass
class FamilyElderSummary:
    title: str
    text: str


@dataclass
class FamilyReminderItem:
    reminder_id: int
    task: str
    reminder_time: str
    frequency: str
    status: str


@dataclass
class FamilyRiskEventItem:
    event_id: str
    time: str
    event_type: str
    level: str
    summary: str


@dataclass
class FamilyOverview:
    elderly_user_id: int
    elderly_name: str
    generated_at: str
    elder_summary: FamilyElderSummary
    mood_assessment: FamilyMoodAssessment
    summary_source: str = "local"
    recent_reminders: List[FamilyReminderItem] = field(default_factory=list)
    recent_risk_events: List[FamilyRiskEventItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class FamilyAssistantReply:
    reply: str
    mode: str
    used_cloud: bool = False
    used_tool: bool = False
    tool_name: str = ""
    tool_result: Optional[Dict[str, Any]] = None
    overview: Optional[FamilyOverview] = None
    highlights: List[FamilyChatHighlight] = field(default_factory=list)
    trace: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "reply": self.reply,
            "mode": self.mode,
            "used_cloud": self.used_cloud,
            "used_tool": self.used_tool,
            "tool_name": self.tool_name,
            "tool_result": self.tool_result,
            "overview": self.overview.to_dict() if self.overview is not None else None,
            "highlights": [asdict(item) for item in self.highlights],
            "trace": dict(self.trace or {}),
        }
