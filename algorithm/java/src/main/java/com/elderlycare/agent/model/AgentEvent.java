package com.elderlycare.agent.model;

import java.time.LocalDateTime;

/**
 * 智能体事件模型。
 *
 * <p>该模型用于把 Python 内部事件总线中已经形成业务结论的事件，在 Java 侧保留一份“事件事实快照”。
 * Java 只记录结果，不承担总线调度职责。
 *
 * @param id 事件主键
 * @param eventId 上游事件 ID
 * @param userId 用户 ID
 * @param sessionId 会话 ID，可为空
 * @param eventType 事件类型
 * @param priority 优先级
 * @param action 动作标识
 * @param eventPayloadJson 事件载荷快照
 * @param occurredAt 事件发生时间
 * @param createdAt 落库时间
 */
public record AgentEvent(
        long id,
        String eventId,
        long userId,
        Long sessionId,
        String eventType,
        String priority,
        String action,
        String eventPayloadJson,
        LocalDateTime occurredAt,
        LocalDateTime createdAt) {
}
