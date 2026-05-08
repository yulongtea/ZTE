package com.elderlycare.model;

import java.util.List;
import java.util.Map;

/**
 * 首页仪表盘聚合模型。
 *
 * <p>这个对象服务于“前端展示层先跑起来”的目标：
 * controller 只需要返回一份聚合视图，前端就可以直接渲染首页、概览卡片与演示页。
 *
 * @param userCount 用户总数
 * @param activeReminderCount 当前提醒总数
 * @param riskEventCount 风险事件总数
 * @param healthRecordCount 健康记录总数
 * @param users 用户列表
 * @param latestReminders 最新提醒列表
 * @param latestRiskEvents 最新风险事件列表
 * @param latestHealthRecords 最新健康记录列表
 * @param modelService 下游模型服务健康信息
 */
public record DashboardSnapshot(
        long userCount,
        long activeReminderCount,
        long riskEventCount,
        long healthRecordCount,
        List<UserProfile> users,
        List<MedicationReminder> latestReminders,
        List<RiskEvent> latestRiskEvents,
        List<HealthRecord> latestHealthRecords,
        Map<String, Object> modelService) {
}
