package com.elderlycare.agent.dto;

import com.fasterxml.jackson.annotation.JsonAlias;
import com.fasterxml.jackson.databind.JsonNode;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;

/**
 * `write_health_db` 工具参数。
 *
 * <p>该参数结构优先兼容文档里的轻量工具协议：
 * - `type`
 * - `val`
 *
 * <p>同时也兼容更贴近 Java 现有领域模型的别名字段：
 * - `dataType`
 * - `dataValue`
 *
 * @param type 健康指标类型，例如 blood_pressure、blood_sugar
 * @param val 健康数据值，可以是数字或文本，最终会被持久化为字符串
 */
public record WriteHealthDbArgs(
        @NotBlank(message = "write_health_db.type 不能为空")
        @JsonAlias("dataType")
        String type,

        @NotNull(message = "write_health_db.val 不能为空")
        @JsonAlias("dataValue")
        JsonNode val) {
}
