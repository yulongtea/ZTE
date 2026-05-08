package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 会话摘要模型。
 *
 * <p>session 层先只提供最有演示价值的摘要字段：
 * 开始时间、结束时间、消息数。
 * 之后若要接入任务状态机，可继续补充状态字段。
 *
 * @param id 会话主键
 * @param userId 会话所属用户主键
 * @param startedAt 会话开始时间
 * @param endedAt 会话结束时间，未结束时可为空
 * @param messageCount 会话中的消息数量
 */
public record ConversationSessionSummary(
        long id,
        long userId,
        LocalDateTime startedAt,
        LocalDateTime endedAt,
        int messageCount) {
}
