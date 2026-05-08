from __future__ import annotations

import re
from typing import Dict, Iterable, List, Optional

from app.agent.store import AgentStore
from app.mask import MaskModule
from app.voice.types import MaskEntity, MaskResult


ALIAS_PREFIX = {
    "name": "PERSON",
    "address": "PLACE",
    "mobile": "PHONE",
    "email": "EMAIL",
    "QQ": "ACCOUNT",
    "vx": "ACCOUNT",
    "id_card": "IDCARD",
    "account": "ACCOUNT",
}


class PrivacyGuard:
    """Stable privacy aliasing for all content leaving the edge device."""

    def __init__(self, mask_module: Optional[MaskModule] = None, store: Optional[AgentStore] = None) -> None:
        self.mask_module = mask_module or MaskModule()
        self.store = store or AgentStore()

    def mask_for_cloud(self, text: str, user_id: int = 1) -> MaskResult:
        raw = str(text or "")
        base = self.mask_module.mask(raw)
        entities = self._dedupe_entities(base.entities)
        if not entities:
            return base

        masked = raw
        mask_map: Dict[str, Dict[str, str]] = {}
        offset = 0
        for entity in entities:
            prefix = ALIAS_PREFIX.get(entity.entity_type, entity.entity_type.upper())
            alias = self.store.get_or_create_alias(
                user_id=user_id,
                entity_type=entity.entity_type,
                raw_value=entity.entity,
                prefix=prefix,
            )
            start = entity.start + offset
            end = entity.end + offset
            masked = masked[:start] + alias + masked[end:]
            offset += len(alias) - (entity.end - entity.start)
            mask_map[alias] = {"entity": entity.entity, "type": entity.entity_type}

        return MaskResult(
            original_text=raw,
            masked_text=masked,
            mask_map=mask_map,
            entities=entities,
            model_name=base.model_name,
        )

    def build_cloud_prompt(
        self,
        *,
        masked_text: str,
        intent_name: str,
        contexts: Iterable[str],
        mask_map: Dict[str, Dict[str, str]],
        observations: Optional[Iterable[str]] = None,
        direct_answer_only: bool = False,
    ) -> str:
        entity_lines = []
        for alias, payload in mask_map.items():
            entity_lines.append(f"- {alias}: type={payload.get('type', 'unknown')}")
        context_lines = [f"- {item}" for item in contexts if str(item).strip()]
        observation_lines = [f"- {item}" for item in (observations or []) if str(item).strip()]
        return "\n".join(
            [
                "请基于以下端侧脱敏任务包回答，禁止猜测任何真实隐私值。",
                "当前用户通常是老人本人，请优先用温和、自然、生活化的中文回应，像陪伴说话，不像客服或技术系统。",
                f"意图: {intent_name}",
                f"用户输入: {masked_text}",
                "实体别名:",
                *(entity_lines or ["- none"]),
                "本地检索上下文:",
                *(context_lines or ["- none"]),
                "本地工具结果:",
                *(observation_lines or ["- none"]),
                "安全要求:",
                "- 不要要求用户向云端提供真实姓名、地址、账号、密码、手机号或身份证。",
                "- 可以使用 PERSON_1、PLACE_1、ACCOUNT_1 等别名进行推理。",
                "- 如果信息不足，用中文提出一个简短澄清问题。",
                "- 回答默认控制在 1 到 3 句话，简洁、温和、易懂。",
                "- 如果用户是在闲聊、感慨、想念家人、怀念食物、表达身体不舒服或情绪低落，请先回应感受，再自然补一句帮助，不要直接变成命令式建议。",
                "- 如果看到工具结果或结构化信息，请重新组织成人话，不要照搬字段名、代码、JSON、数组或状态值。",
                *(
                    [
                        "回答要求:",
                        "- 本地工具已经执行完成，请直接结合用户原话和工具结果给出最终中文答复。",
                        "- 不要再次调用工具，不要重复索要已经在工具结果中给出的信息。",
                        "- 特别注意：像天气、提醒、设备结果这类内容，请说得像陪伴助手，不要出现技术字段、天气代码或接口格式。",
                    ]
                    if direct_answer_only
                    else []
                ),
            ]
        )

    def unmask(self, text: str, mask_map: Dict[str, Dict[str, str]]) -> str:
        restored = str(text or "")
        for alias, payload in sorted(mask_map.items(), key=lambda item: len(item[0]), reverse=True):
            restored = restored.replace(alias, payload.get("entity", ""))
        return restored

    @staticmethod
    def aliases_in_text(text: str) -> List[str]:
        return re.findall(r"\b(?:PERSON|PLACE|PHONE|EMAIL|ACCOUNT|IDCARD)_\d+\b", str(text or ""))

    @staticmethod
    def _dedupe_entities(entities: Iterable[MaskEntity]) -> List[MaskEntity]:
        ordered = sorted(entities, key=lambda item: (item.start, -(item.end - item.start)))
        result: List[MaskEntity] = []
        occupied: set[int] = set()
        for item in ordered:
            span = set(range(item.start, item.end))
            if span & occupied:
                continue
            occupied.update(span)
            result.append(item)
        return sorted(result, key=lambda item: item.start)
