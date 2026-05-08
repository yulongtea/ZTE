package com.elderlycare.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

/**
 * 工具调用主体。
 *
 * <p>Java 侧不会接收原始 `<tool:...>` 字符串，而是只接收 Python 已经解析好的结构化调用。
 * 这样可以让工具执行入口聚焦在“执行”而不是“猜模型输出”。
 *
 * @param name 工具名，必须命中 Java 注册表白名单
 * @param args 工具参数原文，后续会被转换为具体工具自己的强类型参数 DTO
 */
public record AgentToolCall(
        @NotBlank(message = "tool.name 不能为空")
        String name,

        @NotNull(message = "tool.args 不能为空")
        JsonNode args) {
}
