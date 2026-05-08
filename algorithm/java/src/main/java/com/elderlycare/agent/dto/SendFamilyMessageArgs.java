package com.elderlycare.agent.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * `send_family_message` 工具参数。
 *
 * <p>该工具用于把“联络亲人”类动作统一经由 Java 外部集成层发出。
 * 当前先支持按 provider 选择钉钉或飞书网关；若未指定 provider，则使用系统默认配置。
 *
 * @param target 联系人目标标识，例如钉钉用户 ID、飞书 open_id 或 chat_id
 * @param message 要发送的纯文本消息
 * @param provider 网关提供方，可为空；为空时使用配置中的默认 provider
 */
public record SendFamilyMessageArgs(
        String target,

        @NotBlank(message = "send_family_message.message 不能为空")
        String message,

        String provider) {
}
