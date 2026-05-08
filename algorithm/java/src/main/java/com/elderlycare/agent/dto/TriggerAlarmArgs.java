package com.elderlycare.agent.dto;

/**
 * `trigger_alarm` 工具参数。
 *
 * <p>这是一个高层编排工具，用于把“告警”拆成若干底层动作：
 * - 给家属发消息
 * - 触发 HA 播报或设备动作
 *
 * <p>当前第一版不做复杂编排 DSL，只支持最常见字段，后续如果规则继续复杂化，
 * 再考虑引入更结构化的 alarm plan。
 *
 * @param reason 告警原因，例如 fall、abnormal_wakeup
 * @param level 告警级别，例如 critical、warning
 * @param familyMessage 发给家属的消息，可为空
 * @param familyTarget 家属目标 ID，可为空；为空时使用默认联系人
 * @param provider 消息网关提供方，可为空
 * @param ttsMessage 播报给老人的提示语，可为空
 * @param ttsEntityId TTS 实体 ID，可为空
 * @param mediaPlayerEntityId 媒体播放器实体 ID，可为空
 * @param switchEntityId 要拉起的开关实体 ID，可为空
 */
public record TriggerAlarmArgs(
        String reason,
        String level,
        String familyMessage,
        String familyTarget,
        String provider,
        String ttsMessage,
        String ttsEntityId,
        String mediaPlayerEntityId,
        String switchEntityId) {
}
