from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class IntentPrediction:
    """意图识别结果。"""

    label_id: int
    label_name: str
    confidence: float
    scores: Dict[str, float]


@dataclass
class RouteDecision:
    """路由决策：决定是否走云端。"""

    needs_cloud: bool
    reason: str
    local_reply: Optional[str] = None


@dataclass
class MaskEntity:
    """单个隐私实体。"""

    entity: str
    entity_type: str
    start: int
    end: int


@dataclass
class MaskResult:
    """脱敏结果。"""

    original_text: str
    masked_text: str
    mask_map: Dict[str, Dict[str, str]]
    entities: List[MaskEntity] = field(default_factory=list)
    model_name: str = "regex"


@dataclass
class LLMAgentResult:
    """云端智能体结果。"""

    answer: str
    raw_answer: str
    used_tool: bool
    steps: List[Dict[str, Any]] = field(default_factory=list)


@dataclass
class PipelineResult:
    """语音总链路输出。"""

    input_text: str
    intent: IntentPrediction
    route: RouteDecision
    masked_text: str
    mask_map: Dict[str, Dict[str, str]]
    cloud_answer: str
    final_answer: str
    tts_audio: Optional[bytes]
    trace: Dict[str, Any] = field(default_factory=dict)
