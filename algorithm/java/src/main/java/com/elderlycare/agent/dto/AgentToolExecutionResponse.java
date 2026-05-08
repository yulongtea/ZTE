package com.elderlycare.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;

/**
 * 统一工具执行响应。
 *
 * <p>无论底层执行的是本地数据库写入还是外部系统调用，返回给 Python 的外层结构都保持一致。
 * 这样 Python 后续继续拼装回复、播报或事件流转时，不需要针对不同工具写分叉协议。
 *
 * @param requestId 本次执行请求 ID
 * @param status 执行状态，取值为 pending、succeeded、failed
 * @param tool 实际执行的工具名
 * @param result 工具产出的结构化结果，可为空
 * @param sideEffects 持久化或外部系统副作用说明，方便上游理解执行结果
 * @param error 失败时的标准错误对象；成功时为 null
 */
public record AgentToolExecutionResponse(
        String requestId,
        String status,
        String tool,
        JsonNode result,
        List<ToolSideEffect> sideEffects,
        ToolExecutionError error) {
}
