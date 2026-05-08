package com.elderlycare.agent.model;

import java.time.LocalDateTime;

/**
 * 工具执行日志模型。
 *
 * <p>该模型记录每一次经由 Java 工具编排中心执行的请求生命周期，
 * 是幂等、审计、排障和后续重试分析的基础数据对象。
 *
 * @param id 日志主键
 * @param requestId 上游幂等请求 ID
 * @param sessionId 所属会话 ID，可为空
 * @param userId 所属用户 ID
 * @param triggerType 触发事件类型
 * @param triggerEventId 触发事件 ID
 * @param toolName 工具名
 * @param toolArgsJson 工具参数原文 JSON
 * @param status 执行状态
 * @param resultJson 结果 JSON
 * @param sideEffectsJson 副作用 JSON
 * @param errorCode 错误码
 * @param errorMessage 错误信息
 * @param createdAt 创建时间
 * @param updatedAt 更新时间
 */
public record ToolExecutionLog(
        long id,
        String requestId,
        Long sessionId,
        long userId,
        String triggerType,
        String triggerEventId,
        String toolName,
        String toolArgsJson,
        String status,
        String resultJson,
        String sideEffectsJson,
        String errorCode,
        String errorMessage,
        LocalDateTime createdAt,
        LocalDateTime updatedAt) {
}
