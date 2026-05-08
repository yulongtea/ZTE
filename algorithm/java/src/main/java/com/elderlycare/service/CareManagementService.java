package com.elderlycare.service;

import com.elderlycare.model.EmergencyContact;
import com.elderlycare.model.HealthRecord;
import com.elderlycare.model.MedicationReminder;
import com.elderlycare.model.RiskEvent;
import com.elderlycare.repository.EmergencyContactRepository;
import com.elderlycare.repository.HealthRecordRepository;
import com.elderlycare.repository.MedicationReminderRepository;
import com.elderlycare.repository.RiskEventRepository;
import com.elderlycare.exception.ResourceNotFoundException;
import java.util.List;
import org.springframework.stereotype.Service;

/**
 * 看护业务服务。
 *
 * <p>该 service 聚合同一类“老人看护域”的能力，
 * 让 controller 面向业务动作，而不是分散调用多个 repository。
 *
 * <p>这里统一承担两类职责：
 * - 在访问具体看护数据之前，先校验目标用户是否存在
 * - 把提醒、健康记录、紧急联系人、风险事件这些子领域收敛为一致的业务入口
 *
 * <p>这样做可以避免控制器中散落大量重复的存在性校验逻辑。
 */
@Service
public class CareManagementService {
    /**
     * 用户服务，用于在进入看护子资源操作前先确认用户存在。
     */
    private final UserService userService;
    /**
     * 用药提醒仓储。
     */
    private final MedicationReminderRepository medicationReminderRepository;
    /**
     * 健康记录仓储。
     */
    private final HealthRecordRepository healthRecordRepository;
    /**
     * 紧急联系人仓储。
     */
    private final EmergencyContactRepository emergencyContactRepository;
    /**
     * 风险事件仓储。
     */
    private final RiskEventRepository riskEventRepository;
    private final RagService ragService;

    /**
     * @param userService 用户服务
     * @param medicationReminderRepository 用药提醒仓储
     * @param healthRecordRepository 健康记录仓储
     * @param emergencyContactRepository 紧急联系人仓储
     * @param riskEventRepository 风险事件仓储
     */
    public CareManagementService(
            UserService userService,
            MedicationReminderRepository medicationReminderRepository,
            HealthRecordRepository healthRecordRepository,
            EmergencyContactRepository emergencyContactRepository,
            RiskEventRepository riskEventRepository,
            RagService ragService) {
        this.userService = userService;
        this.medicationReminderRepository = medicationReminderRepository;
        this.healthRecordRepository = healthRecordRepository;
        this.emergencyContactRepository = emergencyContactRepository;
        this.riskEventRepository = riskEventRepository;
        this.ragService = ragService;
    }

    /**
     * 查询某个用户的全部用药提醒。
     *
     * @param userId 用户主键
     * @return 当前用户的用药提醒列表
     */
    public List<MedicationReminder> listReminders(long userId) {
        userService.getUser(userId);
        return medicationReminderRepository.findByUserId(userId);
    }

    /**
     * 创建用药提醒。
     *
     * <p>这里先调用 {@link UserService#getUser(long)} 做存在性校验，
     * 避免在子表里写出指向无效用户的数据。
     *
     * @param userId 用户主键
     * @param medicationName 药品名称
     * @param dosage 剂量描述
     * @param reminderTime 提醒时间，当前以字符串形式直接透传
     * @param frequency 提醒频率
     * @return 新建的用药提醒
     */
    public MedicationReminder createReminder(long userId, String medicationName, String dosage, String reminderTime, String frequency) {
        return createReminder(userId, medicationName, dosage, reminderTime, frequency, "");
    }

    public MedicationReminder createReminder(long userId, String medicationName, String dosage, String reminderTime, String frequency, String drugCategory) {
        userService.getUser(userId);
        MedicationReminder reminder = medicationReminderRepository.create(userId, medicationName, dosage, reminderTime, frequency, drugCategory);
        ragService.syncStructuredFactsForUser(userId);
        return reminder;
    }

    /**
     * 查询某个用户的健康记录。
     *
     * @param userId 用户主键
     * @return 健康记录列表
     */
    public List<HealthRecord> listHealthRecords(long userId) {
        userService.getUser(userId);
        return healthRecordRepository.findByUserId(userId);
    }

    /**
     * 写入健康记录。
     *
     * @param userId 用户主键
     * @param dataType 数据类型，例如血压、血糖
     * @param dataValue 数据值文本
     * @return 新建的健康记录
     */
    public HealthRecord createHealthRecord(long userId, String dataType, String dataValue) {
        userService.getUser(userId);
        HealthRecord record = healthRecordRepository.create(userId, dataType, dataValue);
        ragService.syncStructuredFactsForUser(userId);
        return record;
    }

    /**
     * 查询指定用户的紧急联系人。
     *
     * @param userId 用户主键
     * @return 联系人列表
     */
    public List<EmergencyContact> listContacts(long userId) {
        userService.getUser(userId);
        return emergencyContactRepository.findByUserId(userId);
    }

    /**
     * 新增紧急联系人。
     *
     * @param userId 用户主键
     * @param contactName 联系人姓名
     * @param contactPhone 联系电话
     * @param relationship 与老人关系
     * @param priority 通知优先级，值越小优先级越高
     * @return 新建联系人对象
     */
    public EmergencyContact createContact(long userId, String contactName, String contactPhone, String relationship, int priority) {
        userService.getUser(userId);
        EmergencyContact contact = emergencyContactRepository.create(userId, contactName, contactPhone, relationship, priority);
        ragService.syncStructuredFactsForUser(userId);
        return contact;
    }

    /**
     * 查询指定用户的风险事件。
     *
     * @param userId 用户主键
     * @return 风险事件列表
     */
    public List<RiskEvent> listRiskEvents(long userId) {
        userService.getUser(userId);
        return riskEventRepository.findByUserId(userId);
    }

    /**
     * 新增风险事件。
     *
     * @param userId 用户主键
     * @param eventType 事件类型，例如跌倒、静止异常
     * @param confirmed 是否已人工确认
     * @param confidence 算法给出的置信度，可为空
     * @return 新建风险事件对象
     */
    public RiskEvent createRiskEvent(long userId, String eventType, boolean confirmed, Double confidence) {
        userService.getUser(userId);
        return riskEventRepository.create(userId, eventType, confirmed, confidence);
    }

    /**
     * 删除用药提醒。
     *
     * @param userId 用户主键（用于存在性校验）
     * @param reminderId 提醒主键
     */
    public void deleteReminder(long userId, long reminderId) {
        userService.getUser(userId);
        int affected = medicationReminderRepository.deleteById(reminderId);
        if (affected == 0) {
            throw new ResourceNotFoundException("用药提醒不存在: " + reminderId);
        }
    }

    /**
     * 删除健康记录。
     *
     * @param userId 用户主键（用于存在性校验）
     * @param recordId 记录主键
     */
    public void deleteHealthRecord(long userId, long recordId) {
        userService.getUser(userId);
        int affected = healthRecordRepository.deleteById(recordId);
        if (affected == 0) {
            throw new ResourceNotFoundException("健康记录不存在: " + recordId);
        }
    }

    /**
     * 删除紧急联系人。
     *
     * @param userId 用户主键（用于存在性校验）
     * @param contactId 联系人主键
     */
    public void deleteContact(long userId, long contactId) {
        userService.getUser(userId);
        int affected = emergencyContactRepository.deleteById(contactId);
        if (affected == 0) {
            throw new ResourceNotFoundException("紧急联系人不存在: " + contactId);
        }
    }
}
