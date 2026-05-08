from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class AgentRequest:
    text: str
    intent: Any
    route: Any
    user_id: int = 1
    session_id: Optional[int] = None
    fine_intent: Optional[str] = None
    slots: Dict[str, Any] = field(default_factory=dict)


@dataclass
class PlanResult:
    mode: str
    reason: str
    needs_cloud: bool = False
    needs_rag: bool = False
    tool_name: Optional[str] = None
    tool_args: Dict[str, Any] = field(default_factory=dict)


@dataclass
class RetrievedContext:
    source: str
    text: str
    score: float
    privacy_level: str = "public"
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class AgentResult:
    input_text: str
    final_answer: str
    masked_text: str
    mask_map: Dict[str, Dict[str, str]]
    cloud_answer: str = ""
    cloud_latency_ms: float = 0.0
    used_cloud: bool = False
    used_tool: bool = False
    tool_results: List[Dict[str, Any]] = field(default_factory=list)
    retrieved_context: List[RetrievedContext] = field(default_factory=list)
    plan: Optional[PlanResult] = None
    steps: List[Dict[str, Any]] = field(default_factory=list)
    trace: Dict[str, Any] = field(default_factory=dict)
    rag_cloud_prompt: str = ""
