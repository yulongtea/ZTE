package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/**
 * 写入会话消息请求。
 *
 * @param role 消息角色，当前只允许 user 或 assistant，确保消息结构简单稳定
 * @param content 消息正文
 */
public record CreateMessageRequest(
        @NotBlank(message = "role 不能为空")
        @Pattern(regexp = "user|assistant", message = "role 只允许 user 或 assistant")
        String role,

        @NotBlank(message = "content 不能为空")
        String content) {
}
