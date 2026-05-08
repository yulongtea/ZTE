from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, Optional

import numpy as np

from app.agent import AgentCore, AgentRequest
from app.asr import ASRModule
from app.intent import IntentModule, IntentRouter, classify_intent, extract_slots
from app.llm import LLMAgent
from app.mask import MaskModule
from app.tts import TTSModule
from .types import IntentPrediction, PipelineResult


class VoiceAgentPipeline:
    """统一语音链路编排器。

    流程：
    语音输入 -> ASR -> 意图路由 -> (必要时) Mask -> 云端 LLM -> TTS
    """

    def __init__(
        self,
        *,
        asr_module: Optional[ASRModule] = None,
        intent_module: Optional[IntentModule] = None,
        router: Optional[IntentRouter] = None,
        mask_module: Optional[MaskModule] = None,
        llm_agent: Optional[LLMAgent] = None,
        tts_module: Optional[TTSModule] = None,
        agent_core: Optional[AgentCore] = None,
    ) -> None:
        self.asr = asr_module or ASRModule()
        self.intent = intent_module or IntentModule()
        self.router = router or IntentRouter()
        self.mask = mask_module or MaskModule()
        self.tts = tts_module or TTSModule()
        self.agent = agent_core or AgentCore(mask_module=self.mask, cloud_client=llm_agent or LLMAgent())
        self.llm = self.agent.cloud_client

    def process_audio_file(
        self,
        audio_path: str | Path,
        synthesize: bool = True,
        session_id: Optional[int] = None,
    ) -> PipelineResult:
        asr_started = time.perf_counter()
        asr_result = self.asr.transcribe_file(audio_path)
        asr_ms = (time.perf_counter() - asr_started) * 1000.0
        text = str(asr_result.get("text") or "").strip()

        if not text:
            fallback = "抱歉，我刚才没有听清楚，您可以再说一遍吗？"
            return self._build_no_text_result(fallback, asr_result, asr_ms, synthesize=synthesize)

        result = self.process_text(text, synthesize=synthesize, session_id=session_id)
        result.trace["asr"] = asr_result
        result.trace["asr_latency_ms"] = round(asr_ms, 2)
        return result

    def process_audio_array(
        self,
        audio_data: np.ndarray,
        sample_rate: int = 16000,
        synthesize: bool = True,
        session_id: Optional[int] = None,
    ) -> PipelineResult:
        asr_started = time.perf_counter()
        asr_result = self.asr.transcribe_array(audio_data, sample_rate=sample_rate)
        asr_ms = (time.perf_counter() - asr_started) * 1000.0
        text = str(asr_result.get("text") or "").strip()

        if not text:
            fallback = "抱歉，我刚才没有听清楚，您可以再说一遍吗？"
            return self._build_no_text_result(fallback, asr_result, asr_ms, synthesize=synthesize)

        result = self.process_text(text, synthesize=synthesize, session_id=session_id)
        result.trace["asr"] = asr_result
        result.trace["asr_latency_ms"] = round(asr_ms, 2)
        return result

    def process_text(self, text: str, synthesize: bool = True, session_id: Optional[int] = None) -> PipelineResult:
        normalized = str(text or "").strip()

        intent_started = time.perf_counter()
        intent_result = self.intent.classify(normalized)
        intent_ms = (time.perf_counter() - intent_started) * 1000.0

        fine_intent = classify_intent(normalized)[0]
        slots = extract_slots(normalized, fine_intent)
        route = self.router.route(normalized, intent_result)
        agent_started = time.perf_counter()
        agent_result = self.agent.run(
            AgentRequest(
                text=normalized,
                intent=intent_result,
                route=route,
                session_id=session_id,
                fine_intent=fine_intent,
                slots=slots,
            )
        )
        agent_ms = (time.perf_counter() - agent_started) * 1000.0
        final_answer = agent_result.final_answer

        tts_started = time.perf_counter()
        tts_audio = None
        if synthesize and final_answer and self.tts.available():
            tts_audio = self.tts.synthesize(final_answer)
        tts_ms = (time.perf_counter() - tts_started) * 1000.0

        trace = {
            "intent": {
                "label_id": intent_result.label_id,
                "label_name": intent_result.label_name,
                "confidence": intent_result.confidence,
                "scores": intent_result.scores,
                "latency_ms": round(intent_ms, 2),
                "fine_intent": fine_intent,
                "slots": slots,
            },
            "route": {
                "needs_cloud": route.needs_cloud,
                "reason": route.reason,
            },
            "agent": {
                "plan": {
                    "mode": agent_result.plan.mode if agent_result.plan else "",
                    "reason": agent_result.plan.reason if agent_result.plan else "",
                    "needs_cloud": agent_result.plan.needs_cloud if agent_result.plan else False,
                    "needs_rag": agent_result.plan.needs_rag if agent_result.plan else False,
                    "tool_name": agent_result.plan.tool_name if agent_result.plan else None,
                    "tool_args": dict(agent_result.plan.tool_args or {}) if agent_result.plan else {},
                },
                "latency_ms": round(agent_ms, 2),
                "used_cloud": agent_result.used_cloud,
                "used_rag": bool(agent_result.retrieved_context),
                "used_tool": agent_result.used_tool,
                "mask_count": len(agent_result.mask_map),
                "tool_results": list(agent_result.tool_results or []),
                "steps": agent_result.steps,
                "rag_cloud_prompt": agent_result.rag_cloud_prompt,
                "retrieved_context": [
                    {
                        "source": item.source,
                        "score": item.score,
                        "privacy_level": item.privacy_level,
                        "metadata": item.metadata,
                    }
                    for item in agent_result.retrieved_context
                ],
            },
            "mask": {
                "masked_text": agent_result.masked_text,
                "mask_map": agent_result.mask_map,
                "mask_count": len(agent_result.mask_map),
            },
            "llm": {
                "answer": agent_result.cloud_answer,
                "latency_ms": round(float(agent_result.cloud_latency_ms or 0.0), 2),
                "steps": agent_result.steps,
            },
            "tts": {
                "enabled": bool(synthesize and self.tts.available()),
                "generated": tts_audio is not None,
                "latency_ms": round(tts_ms, 2),
                "bytes": len(tts_audio) if tts_audio else 0,
            },
        }

        return PipelineResult(
            input_text=normalized,
            intent=intent_result,
            route=route,
            masked_text=agent_result.masked_text,
            mask_map=agent_result.mask_map,
            cloud_answer=agent_result.cloud_answer,
            final_answer=final_answer,
            tts_audio=tts_audio,
            trace=trace,
        )

    def _build_no_text_result(
        self,
        fallback: str,
        asr_result: Dict[str, Any],
        asr_latency_ms: float,
        *,
        synthesize: bool,
    ) -> PipelineResult:
        intent = IntentPrediction(
            label_id=-1,
            label_name="未识别",
            confidence=0.0,
            scores={},
        )
        tts_audio = self.tts.synthesize(fallback) if synthesize and self.tts.available() else None
        return PipelineResult(
            input_text="",
            intent=intent,
            route=self.router.route("", intent),
            masked_text="",
            mask_map={},
            cloud_answer="",
            final_answer=fallback,
            tts_audio=tts_audio,
            trace={
                "asr": asr_result,
                "asr_latency_ms": round(asr_latency_ms, 2),
                "reason": "empty_asr",
            },
        )
