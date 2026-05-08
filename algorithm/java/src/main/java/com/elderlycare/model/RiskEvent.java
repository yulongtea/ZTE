package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 风险事件模型。
 *
 * <p>当前用 confirmed / resolvedAt 表示事件流转状态，
 * 适合先支撑摔倒检测、静止异常和紧急求助三类基础演示。
 *
 * @param id 风险事件主键
 * @param userId 所属用户主键
 * @param eventType 风险事件类型
 * @param detectedAt 事件检测时间
 * @param confirmed 是否已被人工确认
 * @param resolvedAt 事件解决时间，未解决时可为空
 * @param confidence 风险置信度，可为空
 */
public record RiskEvent(
        long id,
        long userId,
        String eventType,
        LocalDateTime detectedAt,
        boolean confirmed,
        LocalDateTime resolvedAt,
        Double confidence) {
}
