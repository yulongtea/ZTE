package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 用药提醒模型。
 *
 * <p>当前版本先围绕赛题 MVP 建立最小可用结构：
 * 药名、剂量、提醒时间、频率。
 * 后续如需支持复杂 cron、启停状态、服药确认等能力，可以在该模型基础上扩展。
 *
 * @param id 提醒主键
 * @param userId 所属用户主键
 * @param medicationName 药品名称
 * @param dosage 剂量描述
 * @param reminderTime 提醒时间
 * @param frequency 提醒频率
 * @param createdAt 创建时间
 */
public record MedicationReminder(
        long id,
        long userId,
        String medicationName,
        String dosage,
        String reminderTime,
        String frequency,
        String drugCategory,
        LocalDateTime createdAt) {
}
