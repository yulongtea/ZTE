package com.elderlycare.agent.dto;

import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.NotBlank;

/**
 * `ha_device_action` 工具参数。
 *
 * <p>该工具把 Home Assistant 中的服务调用抽象成统一动作：
 * - `domain` 对应服务域，例如 `tts`、`switch`、`camera`
 * - `service` 对应服务名，例如 `speak`、`turn_on`、`snapshot`
 * - `targetEntityId` 是最常见目标对象
 * - `serviceData` 则承载其余动态参数
 *
 * <p>这种建模方式比为每个 HA 服务单独定义一个 Java 工具更灵活，
 * 也更适合作为第一阶段的外部集成占位结构。
 *
 * @param domain Home Assistant 服务域
 * @param service Home Assistant 服务名
 * @param targetEntityId 目标实体 ID，可为空
 * @param targetDeviceId 目标设备 ID，可为空
 * @param serviceData 服务参数，可为空
 */
public record HaDeviceActionArgs(
        @NotBlank(message = "ha_device_action.domain 不能为空")
        String domain,

        @NotBlank(message = "ha_device_action.service 不能为空")
        String service,

        String targetEntityId,

        String targetDeviceId,

        JsonNode serviceData) {
}
