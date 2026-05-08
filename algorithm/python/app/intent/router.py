from __future__ import annotations

from dataclasses import dataclass
from typing import Set

from app.voice.types import IntentPrediction, RouteDecision


@dataclass
class RouterConfig:
    cloud_intents: Set[str]
    low_confidence_cloud_threshold: float = 0.45


class IntentRouter:
    """按意图决定是否走云端。"""

    def __init__(self, config: RouterConfig | None = None) -> None:
        self.config = config or RouterConfig(cloud_intents={"查询天气"})

    def route(self, text: str, intent: IntentPrediction) -> RouteDecision:
        normalized = str(text or "").strip()
        label = intent.label_name

        if label in self.config.cloud_intents:
            return RouteDecision(needs_cloud=True, reason=f"意图[{label}]需要云端推理/工具调用")

        if intent.confidence < self.config.low_confidence_cloud_threshold and len(normalized) >= 16:
            return RouteDecision(needs_cloud=True, reason="意图置信度较低，触发云端兜底")

        if label == "紧急求助":
            return RouteDecision(
                needs_cloud=False,
                reason="紧急求助优先本地闭环",
                local_reply="我检测到您可能遇到紧急情况，正在为您准备联系家属和求助流程。",
            )

        if label in {"健康/设备管理", "健康管理", "设备管理"}:
            return RouteDecision(
                needs_cloud=False,
                reason="健康/设备类请求先尝试端侧解析与工具命中，未命中再由 Planner 升级到云端",
            )

        if label == "闲聊寒暄":
            return RouteDecision(
                needs_cloud=True,
                reason="闲聊寒暄走云端回答以提升自然度",
            )

        return RouteDecision(
            needs_cloud=True,
            reason="默认走云端回答",
        )
