package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 对话消息模型。
 *
 * <p>该模型故意保持简单，便于快速建立多轮对话最基础的数据闭环：
 * 用户消息写入、助手消息回写、历史拉取。
 *
 * @param id 消息主键
 * @param sessionId 所属会话主键
 * @param role 消息角色，例如 user 或 assistant
 * @param content 消息正文
 * @param createdAt 消息创建时间
 */
public record ConversationMessage(
        long id,
        long sessionId,
        String role,
        String content,
        LocalDateTime createdAt) {
}
