package com.elderlycare.agent.dto;

import com.fasterxml.jackson.annotation.JsonAlias;
import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;

/**
 * `create_risk_event` 工具参数。
 *
 * <p>该工具用于把 Python 已判定的风险结果，统一回写到 Java 业务域。
 * Java 在这一阶段不负责再次做风险识别，只负责把已经决策过的结果可靠持久化。
 *
 * @param eventType 风险事件类型，例如 fall、sitting_too_long
 * @param confirmed 是否已经被人工确认
 * @param confidence 置信度，可为空
 */
public record CreateRiskEventArgs(
        @NotBlank(message = "create_risk_event.eventType 不能为空")
        @JsonAlias("type")
        String eventType,

        boolean confirmed,

        @DecimalMin(value = "0.0", message = "create_risk_event.confidence 不能小于 0")
        @DecimalMax(value = "1.0", message = "create_risk_event.confidence 不能大于 1")
        Double confidence) {
}
