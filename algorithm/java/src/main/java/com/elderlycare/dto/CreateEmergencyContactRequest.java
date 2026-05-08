package com.elderlycare.dto;

import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;

/**
 * 创建紧急联系人请求。
 *
 * <p>该 DTO 描述前端创建联系人时允许提交的最小字段集。
 *
 * @param contactName 联系人姓名，用于展示和通知链路识别
 * @param contactPhone 联系人电话，后续可作为短信、电话或外呼能力的目标地址
 * @param relationship 联系人与老人之间的关系描述，例如女儿、社区护理站
 * @param priority 通知优先级，数字越小表示越先通知
 */
public record CreateEmergencyContactRequest(
        @NotBlank(message = "contactName 不能为空")
        String contactName,

        @NotBlank(message = "contactPhone 不能为空")
        String contactPhone,

        @NotBlank(message = "relationship 不能为空")
        String relationship,

        @Min(value = 0, message = "priority 不能小于 0")
        int priority) {
}
