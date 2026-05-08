package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.dto.WriteHealthDbArgs;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.model.HealthRecord;
import com.elderlycare.service.CareManagementService;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * 健康数据写入执行器。
 *
 * <p>该执行器负责把 Python 或模型提取出的健康指标，通过现有看护业务服务写入 Java 数据域。
 * 它不关心幂等、日志和统一错误协议，这些由编排层负责。
 */
@Component
public class WriteHealthDbExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "write_health_db";

    /**
     * 参数解析器。
     */
    private final ToolArgumentResolver toolArgumentResolver;
    /**
     * 看护业务服务。
     */
    private final CareManagementService careManagementService;
    /**
     * JSON 对象映射器，用于组装返回结果。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param toolArgumentResolver 参数解析器
     * @param careManagementService 看护业务服务
     * @param objectMapper JSON 对象映射器
     */
    public WriteHealthDbExecutor(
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
     * 执行健康数据写入。
     *
     * @param request 工具执行请求
     * @return 创建结果与副作用描述
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        WriteHealthDbArgs args = toolArgumentResolver.resolve(request.tool().args(), WriteHealthDbArgs.class);
        String dataValue = args.val().isNumber() ? args.val().numberValue().toString() : args.val().asText();
        HealthRecord record = careManagementService.createHealthRecord(request.userId(), args.type(), dataValue);
        return new ToolExecutionOutcome(
                objectMapper.valueToTree(new HealthWriteResult(record.id(), record.dataType(), record.dataValue())),
                List.of(new ToolSideEffect("health_record_created", record.id())));
    }

    /**
     * 健康写入结果。
     *
     * @param recordId 记录 ID
     * @param dataType 数据类型
     * @param dataValue 数据值
     */
    private record HealthWriteResult(
            long recordId,
            String dataType,
            String dataValue) {
    }
}
