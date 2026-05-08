package com.elderlycare.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import java.util.List;

/**
 * 工具执行器内部返回结果。
 *
 * <p>这是编排层和具体执行器之间的内部对象，不直接暴露给外部协议。
 * 它把“结果内容”和“副作用列表”收敛成统一返回值，方便编排层写日志与组装响应。
 *
 * @param result 工具的核心执行结果
 * @param sideEffects 工具执行产生的持久化或外部副作用
 */
public record ToolExecutionOutcome(
        JsonNode result,
        List<ToolSideEffect> sideEffects) {
}
