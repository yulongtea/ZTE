package com.elderlycare.agent.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * `phone_call` 工具参数。
 *
 * <p>该工具用于为老人拨打电话。通过 Home Assistant 的通知服务或
 * 自定义脚本触发电话拨打。参数包括目标联系人和电话号码。
 *
 * @param contactName 联系人姓名
 * @param contactPhone 联系人电话号码
 * @param relationship 与老人的关系，可为空
 */
public record PhoneCallArgs(
        @NotBlank(message = "phone_call.contactName 不能为空")
        String contactName,

        @NotBlank(message = "phone_call.contactPhone 不能为空")
        String contactPhone,

        String relationship) {
}
