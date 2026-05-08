package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * 创建健康记录请求。
 *
 * @param dataType 健康数据类型，例如血压、血糖、心率
 * @param dataValue 健康数据值，当前先以文本形式保存，方便兼容不同指标格式
 */
public record CreateHealthRecordRequest(
        @NotBlank(message = "dataType 不能为空")
        String dataType,

        @NotBlank(message = "dataValue 不能为空")
        String dataValue) {
}
