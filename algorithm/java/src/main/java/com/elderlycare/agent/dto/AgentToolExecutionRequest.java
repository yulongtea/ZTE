package com.elderlycare.agent.dto;

import jakarta.validation.Valid;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.Map;

/**
 * 统一工具执行入口请求。
 *
 * <p>该 DTO 是 Python Agent Pipeline 与 Java 工具编排中心之间的主协议。
 * Python 侧负责把原始模型输出或事件决策结果，整理为标准 JSON 后再调用 Java。
 *
 * <p>这样可以把职责边界保持清晰：
 * - Python 负责感知、推理、工具意图提取
 * - Java 负责鉴权边界内的业务执行、日志落盘和外部副作用
 *
 * @param requestId 幂等请求 ID，用于避免 Python 重试时重复执行副作用
 * @param sessionId 会话 ID，可为空；某些事件型工具调用不一定依附于对话会话
 * @param userId 目标用户 ID，所有工具执行都要最终归属到具体业务用户
 * @param source 调用来源标识，例如 agent_pipeline、scheduler、manual
 * @param trigger 触发此次工具调用的事件上下文
 * @param tool 工具调用主体，包含工具名与参数
 * @param context 附加上下文，保留给链路追踪、调试与后续扩展
 */
public record AgentToolExecutionRequest(
        @NotBlank(message = "requestId 不能为空")
        String requestId,

        Long sessionId,

        @NotNull(message = "userId 不能为空")
        Long userId,

        @NotBlank(message = "source 不能为空")
        String source,

        @Valid
        AgentTriggerContext trigger,

        @NotNull(message = "tool 不能为空")
        @Valid
        AgentToolCall tool,

        Map<String, Object> context) {
}
