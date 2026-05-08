from __future__ import annotations

import json
import time
from typing import Optional

from app.agent.cloud_client import CloudLLMClient
from app.agent.knowledge_base import KnowledgeBaseManager
from app.agent.planner import TaskPlanner
from app.agent.privacy import PrivacyGuard
from app.agent.profile_extractor import ProfileExtractor
from app.agent.retriever import HybridRetriever
from app.agent.schemas import AgentRequest, AgentResult, RetrievedContext
from app.agent.store import AgentStore
from app.agent.tool_proxy import ToolProxy
from app.mask import MaskModule


class AgentCore:
    def __init__(
        self,
        *,
        mask_module: Optional[MaskModule] = None,
        cloud_client: Optional[CloudLLMClient] = None,
        store: Optional[AgentStore] = None,
        planner: Optional[TaskPlanner] = None,
        retriever: Optional[HybridRetriever] = None,
        tool_proxy: Optional[ToolProxy] = None,
    ) -> None:
        self.store = store or AgentStore()
        self.privacy = PrivacyGuard(mask_module=mask_module, store=self.store)
        self.profile_extractor = ProfileExtractor(self.store, self.privacy)
        self.planner = planner or TaskPlanner()
        self.retriever = retriever or HybridRetriever(store=self.store)
        self.knowledge_base = KnowledgeBaseManager(store=self.store, retriever=self.retriever)
        self.tool_proxy = tool_proxy or ToolProxy()
        self.cloud_client = cloud_client or CloudLLMClient(tool_proxy=self.tool_proxy)
        if getattr(self.cloud_client, "tool_proxy", None) is None and hasattr(self.cloud_client, "set_tool_proxy"):
            self.cloud_client.set_tool_proxy(self.tool_proxy)

    def run(self, request: AgentRequest) -> AgentResult:
        started = time.perf_counter()
        plan = self.planner.plan(request)
        privacy_result = self.privacy.mask_for_cloud(request.text, user_id=request.user_id)
        profile_facts = self.profile_extractor.extract_and_store(request.text, user_id=request.user_id)
        contexts: list[RetrievedContext] = []
        steps = [{"stage": "plan", "mode": plan.mode, "reason": plan.reason}]
        if profile_facts:
            steps.append({"stage": "profile_extract", "facts": profile_facts})

        if plan.needs_rag:
            contexts = self.retriever.retrieve(
                request.text,
                user_id=request.user_id,
                session_id=request.session_id,
                limit=5,
            )
            steps.append({"stage": "retrieval", "count": len(contexts)})

        if plan.mode == "local_tool" and plan.tool_name:
            try:
                tool_resp = self.tool_proxy.execute(plan.tool_name, plan.tool_args, session_id=request.session_id)
                answer = self.tool_proxy.summarize_tool_result(plan.tool_name, tool_resp)
                self._store_turn(request, answer)
                return AgentResult(
                    input_text=request.text,
                    final_answer=answer,
                    masked_text=privacy_result.masked_text,
                    mask_map=privacy_result.mask_map,
                    used_tool=True,
                    tool_results=[tool_resp],
                    retrieved_context=contexts,
                    plan=plan,
                    steps=steps + [{"stage": "tool", "tool": plan.tool_name}],
                    trace=self._trace(started, privacy_result.model_name, contexts, used_tool=True),
                )
            except Exception as exc:
                steps.append({"stage": "tool", "tool": plan.tool_name, "error": str(exc)})
                plan.needs_cloud = True

        if plan.mode == "local_tool_then_cloud_reply" and plan.tool_name:
            try:
                tool_resp = self.tool_proxy.execute(plan.tool_name, plan.tool_args, session_id=request.session_id)
                steps.append({"stage": "tool", "tool": plan.tool_name})
                cloud_contexts, merged_mask_map = self._mask_contexts_for_cloud(
                    request=request,
                    user_mask_map=privacy_result.mask_map,
                    contexts=contexts,
                )
                observation = self._build_tool_observation(plan.tool_name, tool_resp)
                masked_observation = self.privacy.mask_for_cloud(observation, user_id=request.user_id)
                merged_mask_map.update(masked_observation.mask_map)
                cloud_prompt = self.privacy.build_cloud_prompt(
                    masked_text=privacy_result.masked_text,
                    intent_name=request.intent.label_name,
                    contexts=cloud_contexts,
                    mask_map=merged_mask_map,
                    observations=[masked_observation.masked_text],
                    direct_answer_only=True,
                )
                cloud_result = self.cloud_client.run(
                    cloud_prompt,
                    session_id=request.session_id,
                    allow_tools=False,
                )
                final_answer = self.privacy.unmask(cloud_result.answer, merged_mask_map)
                self._store_turn(request, final_answer)
                return AgentResult(
                    input_text=request.text,
                    final_answer=final_answer,
                    masked_text=privacy_result.masked_text,
                    mask_map=privacy_result.mask_map,
                    cloud_answer=cloud_result.answer,
                    cloud_latency_ms=cloud_result.latency_ms,
                    used_cloud=True,
                    used_tool=True,
                    tool_results=[tool_resp],
                    retrieved_context=contexts,
                    plan=plan,
                    steps=steps + [{"stage": "cloud_answer_from_local_tool", "tool": plan.tool_name}] + cloud_result.steps,
                    trace=self._trace(started, privacy_result.model_name, contexts, used_cloud=True, used_tool=True),
                    rag_cloud_prompt=cloud_prompt,
                )
            except Exception as exc:
                steps.append({"stage": "tool", "tool": plan.tool_name, "error": str(exc)})
                plan.needs_cloud = True

        if plan.mode == "local_reply" and not plan.needs_cloud:
            answer = request.route.local_reply or "好的，我收到您的请求了。"
            self._store_turn(request, answer)
            return AgentResult(
                input_text=request.text,
                final_answer=answer,
                masked_text=privacy_result.masked_text,
                mask_map=privacy_result.mask_map,
                retrieved_context=contexts,
                plan=plan,
                steps=steps,
                trace=self._trace(started, privacy_result.model_name, contexts),
            )

        if plan.mode == "local_rag_or_cloud" and contexts and not plan.needs_cloud:
            answer = self._compose_local_rag_answer(contexts)
            self._store_turn(request, answer)
            return AgentResult(
                input_text=request.text,
                final_answer=answer,
                masked_text=privacy_result.masked_text,
                mask_map=privacy_result.mask_map,
                retrieved_context=contexts,
                plan=plan,
                steps=steps + [{"stage": "local_rag"}],
                trace=self._trace(started, privacy_result.model_name, contexts),
            )

        cloud_contexts, merged_mask_map = self._mask_contexts_for_cloud(
            request=request,
            user_mask_map=privacy_result.mask_map,
            contexts=contexts,
        )
        cloud_prompt = self.privacy.build_cloud_prompt(
            masked_text=privacy_result.masked_text,
            intent_name=request.intent.label_name,
            contexts=cloud_contexts,
            mask_map=merged_mask_map,
        )
        allow_tools = not (
            str(request.fine_intent or "").strip() in {"smalltalk", "greeting", "farewell"}
            or str(request.intent.label_name or "").strip() == "闲聊寒暄"
        )
        cloud_result = self.cloud_client.run(
            cloud_prompt,
            session_id=request.session_id,
            allow_tools=allow_tools,
        )
        final_answer = self.privacy.unmask(cloud_result.answer, merged_mask_map)
        self._store_turn(request, final_answer)
        return AgentResult(
            input_text=request.text,
            final_answer=final_answer,
            masked_text=privacy_result.masked_text,
            mask_map=privacy_result.mask_map,
            cloud_answer=cloud_result.answer,
            cloud_latency_ms=cloud_result.latency_ms,
            used_cloud=True,
            used_tool=cloud_result.used_tool,
            retrieved_context=contexts,
            plan=plan,
            steps=steps + cloud_result.steps,
            trace=self._trace(started, privacy_result.model_name, contexts, used_cloud=True, used_tool=cloud_result.used_tool),
            rag_cloud_prompt=cloud_prompt,
        )

    def _store_turn(self, request: AgentRequest, answer: str) -> None:
        try:
            self.store.add_memory(
                user_id=request.user_id,
                session_id=request.session_id,
                memory_type="dialogue",
                text=f"用户：{request.text}\n助手：{answer}",
                privacy_level="private",
                importance=0.4,
                metadata={"intent": request.intent.label_name},
            )
        except Exception:
            pass

    @staticmethod
    def _compose_local_rag_answer(contexts: list[RetrievedContext]) -> str:
        best = contexts[0].text.strip()
        if not best:
            return "我查了一下本地资料，但没有找到足够明确的信息。"
        return f"我查到的本地资料是：{best}"

    def _mask_contexts_for_cloud(
        self,
        *,
        request: AgentRequest,
        user_mask_map: dict,
        contexts: list[RetrievedContext],
    ) -> tuple[list[str], dict]:
        merged_mask_map = dict(user_mask_map)
        masked_contexts: list[str] = []
        for item in contexts:
            masked = self.privacy.mask_for_cloud(item.text, user_id=request.user_id)
            masked_contexts.append(f"[{item.source}] {masked.masked_text}")
            merged_mask_map.update(masked.mask_map)
        return masked_contexts, merged_mask_map

    def _build_tool_observation(self, tool_name: str, tool_resp: dict) -> str:
        if tool_name == "query_weather":
            natural = self.tool_proxy.summarize_tool_result(tool_name, tool_resp)
            package = {
                "tool": tool_name,
                "summary": natural,
                "status": tool_resp.get("status"),
            }
            return json.dumps(package, ensure_ascii=False)
        package = {
            "tool": tool_name,
            "result": tool_resp,
        }
        return json.dumps(package, ensure_ascii=False)

    @staticmethod
    def _trace(started: float, mask_model: str, contexts: list[RetrievedContext], *, used_cloud: bool = False, used_tool: bool = False) -> dict:
        return {
            "latency_ms": round((time.perf_counter() - started) * 1000.0, 2),
            "mask_model": mask_model,
            "used_cloud": bool(used_cloud),
            "used_rag": bool(contexts),
            "used_tool": bool(used_tool),
            "retrieval_count": len(contexts),
        }
