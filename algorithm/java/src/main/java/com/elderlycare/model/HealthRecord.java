package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 健康记录模型。
 *
 * <p>dataType / dataValue 的设计和当前 SQLite 表结构保持一致，
 * 目的是先快速建立可用接口，再逐步向更强类型的指标模型收敛。
 *
 * @param id 记录主键
 * @param userId 所属用户主键
 * @param dataType 数据类型
 * @param dataValue 数据值文本
 * @param recordedAt 记录时间
 */
public record HealthRecord(
        long id,
        long userId,
        String dataType,
        String dataValue,
        LocalDateTime recordedAt) {
}
