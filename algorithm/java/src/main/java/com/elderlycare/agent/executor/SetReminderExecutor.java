package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.SetReminderArgs;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.model.MedicationReminder;
import com.elderlycare.service.CareManagementService;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * 提醒创建执行器。
 *
 * <p>当前项目还没有独立的“通用提醒”数据模型，因此这里采用兼容式实现：
 * 把工具层的提醒请求先映射到现有 `medication_reminder` 表，确保 Python 侧可以立刻统一经由 Java 下发。
 *
 * <p>这种映射适合当前阶段跑通主链路，但后续若提醒类型继续扩张，应该单独抽象 reminder 域。
 */
@Component
public class SetReminderExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "set_reminder";
    /**
     * 提醒频率默认值。
     */
    private static final String DEFAULT_FREQUENCY = "once";
    /**
     * 占位剂量说明。
     */
    private static final String DEFAULT_DOSAGE = "N/A";

    /**
     * 参数解析器。
     */
    private final ToolArgumentResolver toolArgumentResolver;
    /**
     * 看护业务服务。
     */
    private final CareManagementService careManagementService;
    /**
     * JSON 对象映射器。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param toolArgumentResolver 参数解析器
     * @param careManagementService 看护业务服务
     * @param objectMapper JSON 对象映射器
     */
    public SetReminderExecutor(
            ToolArgumentResolver toolArgumentResolver,
            CareManagementService careManagementService,
            ObjectMapper objectMapper) {
        this.toolArgumentResolver = toolArgumentResolver;
        this.careManagementService = careManagementService;
        this.objectMapper = objectMapper;
    }

    /**
     * @return 当前执行器负责的工具名
     */
    @Override
    public String toolName() {
        return TOOL_NAME;
    }

    /**
     * 执行提醒创建。
     *
     * @param request 工具执行请求
     * @return 创建结果与副作用描述
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        SetReminderArgs args = toolArgumentResolver.resolve(request.tool().args(), SetReminderArgs.class);
        String reminderTime = resolveReminderTime(args);
        MedicationReminder reminder = careManagementService.createReminder(
                request.userId(),
                args.task(),
                args.dosage() == null || args.dosage().isBlank() ? DEFAULT_DOSAGE : args.dosage(),
                reminderTime,
                args.frequency() == null || args.frequency().isBlank() ? DEFAULT_FREQUENCY : args.frequency());
        return new ToolExecutionOutcome(
                objectMapper.valueToTree(new ReminderResult(
                        reminder.id(),
                        reminder.medicationName(),
                        reminder.reminderTime(),
                        reminder.frequency())),
                List.of(new ToolSideEffect("reminder_created", reminder.id())));
    }

    /**
     * 解析提醒时间。
     *
     * <p>优先使用显式给出的 `reminderTime`；若未提供，则退化为“X minutes later”的兼容文本。
     *
     * @param args 提醒参数
     * @return 可持久化的提醒时间文本
     */
    private String resolveReminderTime(SetReminderArgs args) {
        if (args.reminderTime() != null && !args.reminderTime().isBlank()) {
            return args.reminderTime();
        }
        if (args.minutes() != null && args.minutes() > 0) {
            return args.minutes() + " minutes later";
        }
        throw new IllegalArgumentException("set_reminder.reminderTime 和 set_reminder.minutes 至少提供一个");
    }

    /**
     * 提醒创建结果。
     *
     * @param reminderId 提醒 ID
     * @param task 任务描述
     * @param reminderTime 提醒时间文本
     * @param frequency 频率
     */
    private record ReminderResult(
            long reminderId,
            String task,
            String reminderTime,
            String frequency) {
    }
}
