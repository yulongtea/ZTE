package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.HaDeviceActionArgs;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.integration.HomeAssistantClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * Home Assistant 设备动作执行器。
 *
 * <p>该执行器把统一工具协议映射为 HA 服务调用，是 Java 侧接入智能家居动作的基础出口。
 * 当 HA 可用时执行真实调用；当 HA 不可用时，返回明确的状态信息和未执行原因。
 */
@Component
public class HaDeviceActionExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "ha_device_action";

    /**
     * 日志。
     */
    private static final Logger log = LoggerFactory.getLogger(HaDeviceActionExecutor.class);

    /**
     * 参数解析器。
     */
    private final ToolArgumentResolver toolArgumentResolver;
    /**
     * Home Assistant 客户端。
     */
    private final HomeAssistantClient homeAssistantClient;
    /**
     * JSON 映射器。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param toolArgumentResolver 参数解析器
     * @param homeAssistantClient Home Assistant 客户端
     * @param objectMapper JSON 映射器
     */
    public HaDeviceActionExecutor(
            ToolArgumentResolver toolArgumentResolver,
            HomeAssistantClient homeAssistantClient,
            ObjectMapper objectMapper) {
        this.toolArgumentResolver = toolArgumentResolver;
        this.homeAssistantClient = homeAssistantClient;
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
     * 执行 HA 服务调用。
     *
     * <p>当 HA 可用时执行真实调用并在结果中标记成功。
     * 当 HA 不可用时在结果中明确标记未执行状态和原因，
     * 方便上层根据状态生成准确的用户反馈。
     *
     * @param request 工具执行请求
     * @return 执行结果
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        HaDeviceActionArgs args = toolArgumentResolver.resolve(request.tool().args(), HaDeviceActionArgs.class);

        boolean haAvailable = homeAssistantClient.isConfigured();
        boolean callSucceeded = false;

        if (haAvailable) {
            callSucceeded = homeAssistantClient.callService(
                    args.domain(),
                    args.service(),
                    args.targetEntityId(),
                    args.targetDeviceId(),
                    args.serviceData());
        } else {
            log.warn("HA 不可用，设备动作未执行: domain={}, service={}, entity={}",
                    args.domain(), args.service(), args.targetEntityId());
        }

        ObjectNode result = objectMapper.createObjectNode();
        result.put("domain", args.domain());
        result.put("service", args.service());
        result.put("targetEntityId", args.targetEntityId() != null ? args.targetEntityId() : "");
        result.put("targetDeviceId", args.targetDeviceId() != null ? args.targetDeviceId() : "");
        result.put("haAvailable", haAvailable);
        result.put("callSucceeded", callSucceeded);

        if (!haAvailable) {
            result.put("message", String.format(
                    "Home Assistant 未连接，无法执行 %s.%s 操作。请配置 HOME_ASSISTANT_TOKEN 后重试。",
                    args.domain(), args.service()));
        } else if (callSucceeded) {
            result.put("message", String.format(
                    "已执行 %s.%s (目标: %s)。",
                    args.domain(), args.service(),
                    args.targetEntityId() != null ? args.targetEntityId() : args.targetDeviceId()));
        } else {
            result.put("message", String.format(
                    "Home Assistant 调用失败: %s.%s (目标: %s)。",
                    args.domain(), args.service(),
                    args.targetEntityId() != null ? args.targetEntityId() : args.targetDeviceId()));
        }

        String sideEffectType;
        if (!haAvailable) {
            sideEffectType = "ha_not_available";
        } else if (callSucceeded) {
            sideEffectType = "ha_service_called";
        } else {
            sideEffectType = "ha_call_failed";
        }

        return new ToolExecutionOutcome(
                result,
                List.of(new ToolSideEffect(sideEffectType, null)));
    }
}
