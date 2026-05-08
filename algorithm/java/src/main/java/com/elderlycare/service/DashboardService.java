package com.elderlycare.service;

import com.elderlycare.model.DashboardSnapshot;
import com.elderlycare.repository.HealthRecordRepository;
import com.elderlycare.repository.MedicationReminderRepository;
import com.elderlycare.repository.RiskEventRepository;
import com.elderlycare.repository.UserRepository;
import java.util.Map;
import org.springframework.stereotype.Service;

/**
 * 首页聚合服务。
 *
 * <p>这个服务专门解决“页面需要一份概览数据”的问题，
 * 让前端不需要在首屏阶段并发拼太多接口。
 *
 * <p>当前聚合内容包括：
 * - 用户数量与用户列表
 * - 最新提醒、风险事件、健康记录
 * - 模型服务健康状态
 *
 * <p>如果未来首页需要更复杂的指标统计，可以继续在该服务中扩展，
 * 但应尽量保持返回结构偏向“展示快照”，不要混入写操作。
 */
@Service
public class DashboardService {
    /**
     * 用户仓储，用于统计和获取用户列表。
     */
    private final UserRepository userRepository;
    /**
     * 用药提醒仓储。
     */
    private final MedicationReminderRepository medicationReminderRepository;
    /**
     * 风险事件仓储。
     */
    private final RiskEventRepository riskEventRepository;
    /**
     * 健康记录仓储。
     */
    private final HealthRecordRepository healthRecordRepository;
    /**
     * 模型服务客户端，用于获取下游服务健康状态。
     */
    private final ModelServiceClient modelServiceClient;

    /**
     * @param userRepository 用户仓储
     * @param medicationReminderRepository 用药提醒仓储
     * @param riskEventRepository 风险事件仓储
     * @param healthRecordRepository 健康记录仓储
     * @param modelServiceClient 模型服务客户端
     */
    public DashboardService(
            UserRepository userRepository,
            MedicationReminderRepository medicationReminderRepository,
            RiskEventRepository riskEventRepository,
            HealthRecordRepository healthRecordRepository,
            ModelServiceClient modelServiceClient) {
        this.userRepository = userRepository;
        this.medicationReminderRepository = medicationReminderRepository;
        this.riskEventRepository = riskEventRepository;
        this.healthRecordRepository = healthRecordRepository;
        this.modelServiceClient = modelServiceClient;
    }

    /**
     * 生成首页所需的完整数据快照。
     *
     * <p>模型服务是外部依赖，不能因为它短暂不可用就让整个首页接口失败，
     * 因此这里显式兜底为 {@code unreachable} 状态，提升系统可用性。
     *
     * @return 前端首页可直接渲染的聚合数据对象
     */
    public DashboardSnapshot getSnapshot() {
        Map<String, Object> modelHealth;
        try {
            modelHealth = modelServiceClient.health();
        } catch (Exception ex) {
            // 首页概览接口应尽量保证可用，因此把下游故障降级为状态字段。
            modelHealth = Map.of(
                    "status", "unreachable",
                    "message", ex.getMessage());
        }

        return new DashboardSnapshot(
                userRepository.count(),
                medicationReminderRepository.count(),
                riskEventRepository.count(),
                healthRecordRepository.count(),
                userRepository.findAll(),
                medicationReminderRepository.findLatest(5),
                riskEventRepository.findLatest(5),
                healthRecordRepository.findLatest(5),
                modelHealth);
    }
}
