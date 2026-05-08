package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.SendFamilyMessageArgs;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.integration.FamilyGatewayDispatcher;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.List;
import org.springframework.stereotype.Component;

/**
 * 家属消息发送执行器。
 *
 * <p>该执行器负责把“联络亲人”类工具调用，统一路由到钉钉或飞书网关。
 * Java 在这一层只做执行编排，不感知具体业务文案来源；文案由 Python 或上层规则负责产出。
 */
@Component
public class SendFamilyMessageExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "send_family_message";

    /**
     * 参数解析器。
     */
    private final ToolArgumentResolver toolArgumentResolver;
    /**
     * 家属网关分发器。
     */
    private final FamilyGatewayDispatcher familyGatewayDispatcher;
    /**
     * JSON 映射器。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param toolArgumentResolver 参数解析器
     * @param familyGatewayDispatcher 家属网关分发器
     * @param objectMapper JSON 映射器
     */
    public SendFamilyMessageExecutor(
            ToolArgumentResolver toolArgumentResolver,
            FamilyGatewayDispatcher familyGatewayDispatcher,
            ObjectMapper objectMapper) {
        this.toolArgumentResolver = toolArgumentResolver;
        this.familyGatewayDispatcher = familyGatewayDispatcher;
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
     * 执行家属消息发送。
     *
     * @param request 工具执行请求
     * @return 执行结果与副作用描述
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        SendFamilyMessageArgs args = toolArgumentResolver.resolve(request.tool().args(), SendFamilyMessageArgs.class);
        familyGatewayDispatcher.sendMessage(args.provider(), args.target(), args.message());
        String provider = (args.provider() == null || args.provider().isBlank()) ? "dingtalk" : args.provider();
        String target = args.target();
        if (target == null || target.isBlank()) {
            target = "feishu".equals(provider) ? "simulated-feishu-family" : "simulated-dingtalk-family";
        }
        return new ToolExecutionOutcome(
                objectMapper.valueToTree(new FamilyMessageResult(provider, target, args.message(), true)),
                List.of(new ToolSideEffect("family_message_sent", null)));
    }

    /**
     * 家属消息发送结果。
     *
     * @param provider 使用的 provider
     * @param target 目标 ID
     * @param message 消息内容
     */
    private record FamilyMessageResult(
            String provider,
            String target,
            String message,
            boolean simulated) {
    }
}
