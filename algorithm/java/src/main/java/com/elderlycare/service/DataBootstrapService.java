package com.elderlycare.service;

import com.elderlycare.repository.UserRepository;
import com.elderlycare.model.UserProfile;
import org.springframework.boot.CommandLineRunner;
import org.springframework.core.annotation.Order;
import org.springframework.stereotype.Component;

/**
 * 示例数据初始化。
 *
 * <p>项目当前还处在“快速建立可演示骨架”的阶段，
 * 如果首次启动数据库是空的，前端页面和接口会显得没有内容。
 * 因此这里在空库时注入一组最小示例数据，提升可用性和演示稳定性。
 *
 * <p>该类只在“数据库为空”时执行初始化，避免覆盖用户后续真实录入的数据。
 */
@Component
@Order(10)
public class DataBootstrapService implements CommandLineRunner {
    /**
     * 用户仓储，用于判断是否已经存在初始化数据，并创建基础用户。
     */
    private final UserRepository userRepository;
    /**
     * 看护业务服务，用于批量写入提醒、记录、联系人和风险事件。
     */
    private final CareManagementService careManagementService;
    /**
     * 会话服务，用于初始化演示对话。
     */
    private final ConversationService conversationService;
    private final RagService ragService;

    /**
     * @param userRepository 用户仓储
     * @param careManagementService 看护业务服务
     * @param conversationService 会话服务
     */
    public DataBootstrapService(
            UserRepository userRepository,
            CareManagementService careManagementService,
            ConversationService conversationService,
            RagService ragService) {
        this.userRepository = userRepository;
        this.careManagementService = careManagementService;
        this.conversationService = conversationService;
        this.ragService = ragService;
    }

    /**
     * 在应用启动后检查数据库是否为空，若为空则注入一组演示数据。
     *
     * @param args 启动参数，当前未使用
     */
    @Override
    public void run(String... args) {
        UserProfile defaultElderly = userRepository.createWithIdIfAbsent(1L, "zhang_lao_default", "elderly");
        ensureDefaultCareData(defaultElderly.id());

        if (userRepository.count() > 1) {
            // 数据库中已有数据时直接跳过，避免重复插入样例记录。
            return;
        }

        var family = userRepository.create("li_jia_shu", "family");

        var session = conversationService.createSession(defaultElderly.id());
        conversationService.createMessage(session.id(), "user", "每天早上 8 点提醒我吃降压药。");
        conversationService.createMessage(session.id(), "assistant", "好的，已为您创建每日 08:00 的用药提醒。");

        var familySession = conversationService.createSession(family.id());
        conversationService.createMessage(familySession.id(), "user", "帮我查看最近三天的健康记录。");
        conversationService.createMessage(familySession.id(), "assistant", "最近三天血压和血糖整体平稳，建议继续按时记录。");
        ragService.syncStructuredFactsForUser(defaultElderly.id());
    }

    private void ensureDefaultCareData(long userId) {
        if (careManagementService.listReminders(userId).isEmpty()) {
            careManagementService.createReminder(userId, "缬沙坦", "1片", "08:00", "daily", "降压药");
            careManagementService.createReminder(userId, "阿司匹林", "1片", "20:00", "daily", "抗血小板药");
        }
        if (careManagementService.listHealthRecords(userId).isEmpty()) {
            careManagementService.createHealthRecord(userId, "blood_pressure", "136/84 mmHg");
            careManagementService.createHealthRecord(userId, "blood_sugar", "6.1 mmol/L");
        }
        if (careManagementService.listContacts(userId).isEmpty()) {
            careManagementService.createContact(userId, "李女士", "13800000001", "daughter", 1);
            careManagementService.createContact(userId, "社区护理站", "400-800-9000", "community", 2);
        }
        if (careManagementService.listRiskEvents(userId).isEmpty()) {
            careManagementService.createRiskEvent(userId, "fall", false, 0.28);
        }
    }
}
