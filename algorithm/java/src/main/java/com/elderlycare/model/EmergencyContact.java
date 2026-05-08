package com.elderlycare.model;

/**
 * 紧急联系人模型。
 *
 * <p>priority 用于后续实现“按优先级依次通知家属/护理人员”的稳定链路。
 *
 * @param id 联系人主键
 * @param userId 所属用户主键
 * @param contactName 联系人姓名
 * @param contactPhone 联系电话
 * @param relationship 与老人之间的关系
 * @param priority 通知优先级，数字越小优先级越高
 */
public record EmergencyContact(
        long id,
        long userId,
        String contactName,
        String contactPhone,
        String relationship,
        int priority) {
}
