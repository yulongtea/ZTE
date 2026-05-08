package com.elderlycare.dto;

import jakarta.validation.constraints.DecimalMax;
import jakarta.validation.constraints.DecimalMin;
import jakarta.validation.constraints.NotBlank;

/**
 * 创建风险事件请求。
 *
 * @param eventType 风险事件类型，例如跌倒、久坐不动、紧急求助
 * @param confirmed 事件是否已被人工确认
 * @param confidence 风险置信度，范围 0 到 1，可为空
 */
public record CreateRiskEventRequest(
        @NotBlank(message = "eventType 不能为空")
        String eventType,

        boolean confirmed,

        @DecimalMin(value = "0.0", message = "confidence 不能小于 0")
        @DecimalMax(value = "1.0", message = "confidence 不能大于 1")
        Double confidence) {
}
