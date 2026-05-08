package com.elderlycare.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;

/**
 * 工具调用触发上下文。
 *
 * <p>该对象用于把 Python 事件总线中已经决策完成的事件事实，作为 Java 侧的业务追踪信息保存下来。
 * Java 不复刻 Python 的进程内队列，只记录“这次工具调用是被什么事件触发的”。
 *
 * @param type 触发类型，例如 speech_text、video_event、scheduler
 * @param timestamp 事件时间戳，按秒级 Unix 时间传输
 * @param eventId Python 侧事件唯一标识，用于事件追踪与去重
 * @param priority 事件优先级，例如 high、normal、low
 * @param action 事件动作，例如 fall_detected、sitting_too_long
 * @param payload 事件原始载荷快照，便于排障与回放
 */
public record AgentTriggerContext(
        String type,
        Long timestamp,
        String eventId,
        String priority,
        String action,
        JsonNode payload) {
}
