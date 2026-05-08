package com.elderlycare.agent.dto;

import jakarta.validation.constraints.NotBlank;

/**
 * `set_reminder` 工具参数。
 *
 * <p>当前 Java 领域模型只有 `medication_reminder` 表，没有通用提醒表。
 * 因此第一阶段先做兼容映射：
 * - `task` 作为提醒主题并落到 `medication_name`
 * - `dosage` 允许为空，缺省时写入占位值
 * - `reminderTime` 或 `minutes` 二选一提供
 * - `frequency` 为空时默认为 `once`
 *
 * <p>后续如果项目需要真正的通用提醒中心，应新增独立 reminder 表，而不是长期复用药物提醒表。
 *
 * @param task 提醒任务描述，例如“吃降压药”
 * @param reminderTime 绝对提醒时间文本，例如 08:00、2026-04-13 18:00
 * @param minutes 相对延迟分钟数，例如 30 表示 30 分钟后提醒
 * @param frequency 提醒频率，缺省为 once
 * @param dosage 剂量描述，药物类提醒可填写“1片”等；为空时写入 `N/A`
 */
public record SetReminderArgs(
        @NotBlank(message = "set_reminder.task 不能为空")
        String task,

        String reminderTime,

        Integer minutes,

        String frequency,

        String dosage) {
}
