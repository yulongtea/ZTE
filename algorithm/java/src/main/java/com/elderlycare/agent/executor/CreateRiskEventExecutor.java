package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.CreateRiskEventArgs;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.model.RiskEvent;
import com.elderlycare.service.CareManagementService;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * 风险事件创建执行器。
 *
 * <p>该执行器把 Python 风险识别链路给出的最终风险结论，统一写入 Java 风险事件域。
 * 它不重新做算法判断，只负责领域内的可靠持久化。
 */
@Component
public class CreateRiskEventExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "create_risk_event";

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
    public CreateRiskEventExecutor(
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
     * 执行风险事件创建。
     *
     * @param request 工具执行请求
     * @return 创建结果与副作用描述
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        CreateRiskEventArgs args = toolArgumentResolver.resolve(request.tool().args(), CreateRiskEventArgs.class);
        RiskEvent riskEvent = careManagementService.createRiskEvent(
                request.userId(),
                args.eventType(),
                args.confirmed(),
                args.confidence());
        return new ToolExecutionOutcome(
                objectMapper.valueToTree(new RiskEventResult(
                        riskEvent.id(),
                        riskEvent.eventType(),
                        riskEvent.confirmed(),
                        riskEvent.confidence())),
                List.of(new ToolSideEffect("risk_event_created", riskEvent.id())));
    }

    /**
     * 风险事件创建结果。
     *
     * @param riskEventId 风险事件 ID
     * @param eventType 事件类型
     * @param confirmed 是否确认
     * @param confidence 置信度
     */
    private record RiskEventResult(
            long riskEventId,
            String eventType,
            boolean confirmed,
            Double confidence) {
    }
}
