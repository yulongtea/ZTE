from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_deepseek import ChatDeepSeek

from app.agent.tool_proxy import ToolProxy


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_CONFIG_PATH = PROJECT_ROOT / "configs" / "llm_config.yaml"


@dataclass
class CloudLLMResult:
    answer: str
    raw_answer: str
    used_tool: bool
    latency_ms: float = 0.0
    steps: List[Dict[str, Any]] = field(default_factory=list)


class CloudLLMClient:
    """Cloud model client kept behind the edge-side AgentCore."""

    TOOL_SCHEMAS = [
        {
            "name": "query_weather",
            "description": "查询天气预报。仅在用户明确询问天气、温度、下雨概率等信息时调用。",
            "args_schema": {
                "city": "string, required, 城市名或 PLACE_x 脱敏地点别名",
                "days": "integer, optional, 查询天数，默认 1，最大 3",
            },
        }
    ]

    SYSTEM_PROMPT = (
        "你是一个面向老人陪伴场景的语音助手。你的说话对象通常是老人本人。"
        "你的目标不是炫技，而是陪伴、安抚、解释清楚，并尽量让老人听得明白、听得舒服。"
        "回复要自然、温和、简短，优先使用口语化中文，少用技术词、书面词和生硬模板。"
        "如果用户表达情绪、回忆、口味偏好、孤单、想念家人、身体不舒服，请先顺着情绪回应，再给出轻柔、不过度的下一句话。"
        "不要动不动上升到医疗诊断、风险恐吓、复杂说教，也不要像客服一样机械。"
        "你只能基于端侧提供的脱敏上下文回答。"
        "如果看到 PERSON_1、PLACE_1、ACCOUNT_1 等别名，不要猜测真实值。"
        "账号、密码、身份证、电话、地址等隐私信息不得要求用户直接提供给云端。"
        "如果信息不足，可以提出一个简短澄清问题。"
        "你必须严格输出单个 JSON 对象，不能输出 markdown 代码块，不能输出 JSON 之外的解释。"
        "可用工具如下：\n"
        f"{json.dumps(TOOL_SCHEMAS, ensure_ascii=False)}\n"
        "输出只允许两种模式：\n"
        "1. 直接回答："
        '{"mode":"answer","answer":"给用户的中文答复","reason":"可选，简短说明"}\n'
        "2. 调用工具："
        '{"mode":"tool_call","tool_calls":[{"name":"query_weather","args":{"city":"PLACE_1","days":1}}],"reason":"为什么要调用工具"}\n'
        "规则：\n"
        "- tool_calls 必须是数组，每次最多 3 个。\n"
        "- 只有在确实需要外部信息时才调用工具。\n"
        "- 收到 Observation 后，再继续输出 JSON；若信息已足够，输出 answer。\n"
        "- 不要猜测真实隐私值，不要要求用户把真实敏感信息发到云端。\n"
        "- 最终 answer 要像陪伴型老人助手在说话：亲切、自然、简洁、好懂。\n"
        "- 若是天气、生活建议、提醒结果、工具结果，请把信息重新组织成人话，不要暴露 weather_code、JSON 字段名、数组、状态码等底层结构。\n"
        "- 若用户只是闲聊、怀念食物、想念家人、说心情，请先回应感受，不要立刻跳成提醒、打电话、查餐厅、购物、挂号等动作建议。\n"
        "- 若用户确实在求助或明确提出帮忙，再给出下一步建议；建议不要超过 2 个。\n"
        "- 回复长度默认控制在 1 到 3 句话，除非用户明确要求详细说明。\n"
        "- 对于闲聊、感受、回忆、口味偏好这类表达，优先顺着用户情绪自然回应，不要主动扩展成提醒、查餐厅、购物、下单等动作建议。\n"
        "- 只有当用户明确提出“帮我查”“帮我设置”“帮我安排”“帮我提醒”这类请求时，才可以建议后续行动。"
    )
    ANSWER_ONLY_SYSTEM_PROMPT = (
        "你是一个面向老人陪伴场景的语音助手。你的说话对象通常是老人本人。"
        "回答要温和、生活化、像日常说话，不要像技术文档或客服模板。"
        "你只能基于端侧提供的脱敏上下文和本地工具结果回答。"
        "如果看到 PERSON_1、PLACE_1、ACCOUNT_1 等别名，不要猜测真实值。"
        "你必须严格输出单个 JSON 对象，不能输出 markdown 代码块，不能输出 JSON 之外的解释。"
        "请优先把工具结果整理成老人容易听懂的人话，不要暴露 JSON、数组、字段名、天气代码或底层状态。"
        "如果用户表达情绪、怀念、孤单、口味偏好，请先接住情绪，再自然回应。"
        "回答默认控制在 1 到 3 句话，简洁但要有人情味。"
        "对于闲聊、感受、回忆、口味偏好这类表达，请先自然回应，不要擅自建议提醒、查餐厅或其他额外动作。"
        "本轮禁止调用工具，只允许输出："
        '{"mode":"answer","answer":"给用户的中文最终答复","reason":"可选，简短说明"}'
    )

    def __init__(
        self,
        config_path: str | Path = DEFAULT_CONFIG_PATH,
        system_prompt: Optional[str] = None,
        tool_proxy: Optional[ToolProxy] = None,
    ) -> None:
        self.config_path = Path(config_path)
        self.system_prompt = system_prompt or self.SYSTEM_PROMPT
        self.tool_proxy = tool_proxy
        self._llm = self._init_llm()

    def set_tool_proxy(self, tool_proxy: ToolProxy) -> None:
        self.tool_proxy = tool_proxy

    def run(
        self,
        masked_text: str,
        *,
        session_id: Optional[int] = None,
        max_steps: int = 3,
        allow_tools: bool = True,
    ) -> CloudLLMResult:
        started = time.perf_counter()
        if self._llm is None:
            fallback = "当前云端大模型未配置，暂时无法执行云端任务。"
            return CloudLLMResult(
                answer=fallback,
                raw_answer=fallback,
                used_tool=False,
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                steps=[],
            )

        messages: List[Any] = [
            SystemMessage(content=self.system_prompt if allow_tools else self.ANSWER_ONLY_SYSTEM_PROMPT),
            HumanMessage(content=masked_text),
        ]

        if not allow_tools:
            try:
                reply = self._llm.invoke(messages)
                raw = str(reply.content or "").strip()
            except Exception as exc:
                fallback = f"云端调用失败：{exc}"
                return CloudLLMResult(
                    answer=fallback,
                    raw_answer=fallback,
                    used_tool=False,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    steps=[{"step": 1, "error": str(exc), "used_tool": False}],
                )
            payload, payload_error = self._parse_payload(raw)
            answer = self._extract_answer(payload, fallback=raw)
            return CloudLLMResult(
                answer=answer,
                raw_answer=raw,
                used_tool=False,
                latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                steps=[
                    {
                        "step": 1,
                        "raw": raw,
                        "json_protocol": True,
                        "answer_only": True,
                        "parse_error": payload_error,
                        "used_tool": False,
                    }
                ],
            )

        steps: List[Dict[str, Any]] = []
        for step_index in range(1, max_steps + 1):
            try:
                reply = self._llm.invoke(messages)
                raw = str(reply.content or "").strip()
            except Exception as exc:
                fallback = f"云端调用失败：{exc}"
                steps.append({"step": step_index, "error": str(exc), "used_tool": False})
                return CloudLLMResult(
                    answer=fallback,
                    raw_answer=fallback,
                    used_tool=False,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    steps=steps,
                )

            payload, payload_error = self._parse_payload(raw)
            if payload is None:
                answer = self._extract_final(raw)
                steps.append({"step": step_index, "raw": raw, "used_tool": False})
                return CloudLLMResult(
                    answer=answer,
                    raw_answer=raw,
                    used_tool=False,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    steps=steps,
                )

            mode = str(payload.get("mode") or "").strip().lower()
            if mode == "answer":
                answer = self._extract_answer(payload, fallback=raw)
                steps.append(
                    {
                        "step": step_index,
                        "raw": raw,
                        "json_protocol": True,
                        "parse_error": payload_error,
                        "used_tool": False,
                    }
                )
                return CloudLLMResult(
                    answer=answer,
                    raw_answer=raw,
                    used_tool=False,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    steps=steps,
                )

            tool_calls = self._normalize_tool_calls(payload)
            if not tool_calls:
                answer = self._extract_answer(payload, fallback=raw)
                steps.append(
                    {
                        "step": step_index,
                        "raw": raw,
                        "json_protocol": True,
                        "parse_error": payload_error or "empty_tool_calls",
                        "used_tool": False,
                    }
                )
                return CloudLLMResult(
                    answer=answer,
                    raw_answer=raw,
                    used_tool=False,
                    latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
                    steps=steps,
                )

            observations = self._execute_tool_calls(tool_calls, session_id=session_id)
            steps.append(
                {
                    "step": step_index,
                    "raw": raw,
                    "json_protocol": True,
                    "parse_error": payload_error,
                    "used_tool": True,
                    "tool_calls": tool_calls,
                    "observations": observations,
                }
            )
            messages.append(AIMessage(content=raw))
            messages.append(HumanMessage(content=self._build_observation_message(observations)))

        messages.append(HumanMessage(content="请用中文直接给出最终回答。"))
        try:
            final_raw = str(self._llm.invoke(messages).content or "").strip()
        except Exception as exc:
            final_raw = f"云端调用失败：{exc}"
        payload, _ = self._parse_payload(final_raw)
        answer = self._extract_answer(payload, fallback=final_raw)
        return CloudLLMResult(
            answer=answer,
            raw_answer=final_raw,
            used_tool=True,
            latency_ms=round((time.perf_counter() - started) * 1000.0, 2),
            steps=steps,
        )

    def _init_llm(self) -> Optional[ChatDeepSeek]:
        if not self.config_path.exists():
            return None
        try:
            with open(self.config_path, "r", encoding="utf-8") as f:
                cfg = yaml.safe_load(f)["deepseek"]
        except Exception:
            return None

        api_key = str(cfg.get("api_key") or "").strip()
        if not api_key:
            return None

        kwargs: Dict[str, Any] = {
            "api_key": api_key,
            "model": cfg.get("model", "deepseek-chat"),
            "temperature": float(cfg.get("temperature", 0.3)),
            "max_tokens": int(cfg.get("max_tokens", 1024)),
            "top_p": float(cfg.get("top_p", 0.9)),
        }
        if cfg.get("base_url"):
            kwargs["base_url"] = str(cfg["base_url"])

        try:
            return ChatDeepSeek(**kwargs)
        except Exception:
            return None

    @staticmethod
    def _strip_code_fence(raw: str) -> str:
        text = str(raw or "").strip()
        if text.startswith("```"):
            lines = text.splitlines()
            if lines:
                lines = lines[1:]
            if lines and lines[-1].strip() == "```":
                lines = lines[:-1]
            text = "\n".join(lines).strip()
        return text

    def _parse_payload(self, raw: str) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
        text = self._strip_code_fence(raw)
        for candidate in (text, self._extract_json_object(text)):
            if not candidate:
                continue
            try:
                payload = json.loads(candidate)
            except Exception:
                continue
            if isinstance(payload, dict):
                return payload, None

        legacy = self._parse_legacy_action(text)
        if legacy is not None:
            return legacy, "legacy_action_fallback"
        return None, "invalid_json"

    @staticmethod
    def _extract_json_object(raw: str) -> str:
        start = raw.find("{")
        end = raw.rfind("}")
        if start < 0 or end <= start:
            return ""
        return raw[start : end + 1]

    @staticmethod
    def _parse_legacy_action(raw: str) -> Optional[Dict[str, Any]]:
        if "Action:" not in raw:
            return None
        tool_name = ""
        tool_input = ""
        for line in raw.splitlines():
            line = line.strip()
            if line.startswith("Action:"):
                tool_name = line.split(":", 1)[1].strip()
            elif line.startswith("Action Input:"):
                tool_input = line.split(":", 1)[1].strip()
        if not tool_name:
            return None
        mapped_name = "query_weather" if tool_name in {"get_weather", "query_weather"} else tool_name
        return {
            "mode": "tool_call",
            "tool_calls": [
                {
                    "name": mapped_name,
                    "args": {"city": tool_input, "days": 1} if mapped_name == "query_weather" else {"input": tool_input},
                }
            ],
        }

    def _normalize_tool_calls(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        if str(payload.get("mode") or "").strip().lower() != "tool_call":
            return []
        raw_calls = payload.get("tool_calls")
        if not isinstance(raw_calls, list):
            return []
        normalized: List[Dict[str, Any]] = []
        for item in raw_calls[:3]:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            args = item.get("args")
            if not name or not isinstance(args, dict):
                continue
            normalized.append({"name": name, "args": args})
        return normalized

    def _execute_tool_calls(self, tool_calls: List[Dict[str, Any]], *, session_id: Optional[int]) -> List[Dict[str, Any]]:
        observations: List[Dict[str, Any]] = []
        for item in tool_calls:
            tool_name = str(item.get("name") or "").strip()
            args = dict(item.get("args") or {})
            observations.append(
                {
                    "tool": tool_name,
                    "args": args,
                    "result": self._execute_single_tool(tool_name, args, session_id=session_id),
                }
            )
        return observations

    def _execute_single_tool(self, tool_name: str, args: Dict[str, Any], *, session_id: Optional[int]) -> Dict[str, Any]:
        if self.tool_proxy is None:
            return {
                "status": "failed",
                "error": {
                    "errorMessage": "tool proxy unavailable",
                },
            }

        if tool_name != "query_weather":
            return {
                "status": "failed",
                "error": {
                    "errorMessage": f"unsupported tool: {tool_name}",
                },
            }

        city = str(args.get("city") or "").strip()
        days = args.get("days", 1)
        try:
            normalized_days = int(days)
        except Exception:
            normalized_days = 1
        normalized_days = max(1, min(normalized_days, 3))
        return self.tool_proxy.execute(
            tool_name,
            {"city": city, "days": normalized_days},
            session_id=session_id,
        )

    @staticmethod
    def _build_observation_message(observations: List[Dict[str, Any]]) -> str:
        package = {
            "type": "tool_observation",
            "observations": observations,
            "instruction": "请继续严格输出单个 JSON 对象；如果信息已足够，输出 mode=answer。",
        }
        return json.dumps(package, ensure_ascii=False)

    @staticmethod
    def _extract_answer(payload: Optional[Dict[str, Any]], *, fallback: str) -> str:
        if isinstance(payload, dict):
            answer = str(payload.get("answer") or "").strip()
            if answer:
                return answer
        return CloudLLMClient._extract_final(fallback)

    @staticmethod
    def _extract_final(raw: str) -> str:
        text = str(raw or "").strip()
        if "Final Answer:" in text:
            text = text.split("Final Answer:", 1)[1]
        return text.strip()
