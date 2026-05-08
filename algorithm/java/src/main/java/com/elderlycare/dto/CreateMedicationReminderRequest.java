package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * 创建用药提醒请求。
 *
 * @param medicationName 药品名称
 * @param dosage 剂量描述，例如 1 片、5ml
 * @param reminderTime 提醒时间，当前以字符串形式传输，便于先快速跑通流程
 * @param frequency 提醒频率，例如 daily、weekly
 */
public record CreateMedicationReminderRequest(
        @NotBlank(message = "medicationName 不能为空")
        String medicationName,

        @NotBlank(message = "dosage 不能为空")
        String dosage,

        @NotBlank(message = "reminderTime 不能为空")
        String reminderTime,

        @NotBlank(message = "frequency 不能为空")
        String frequency) {
}
