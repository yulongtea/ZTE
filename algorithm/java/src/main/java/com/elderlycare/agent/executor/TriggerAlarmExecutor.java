package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.dto.TriggerAlarmArgs;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.integration.FamilyGatewayDispatcher;
import com.elderlycare.integration.HomeAssistantClient;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * 告警触发执行器。
 *
 * <p>该执行器是一个轻量高层编排器，用于把单个 {@code trigger_alarm} 工具调用拆成多个外部动作：
 * <ul>
 *   <li>给家属发消息</li>
 *   <li>通过 HA 触发播报</li>
 *   <li>通过 HA 触发开关类设备</li>
 * </ul>
 *
 * <p>当 HA 不可用时，TTS 播报和开关动作会在结果中标记为未执行，
 * 但不会静默跳过——上层可以根据状态生成准确的用户反馈。
 */
@Component
public class TriggerAlarmExecutor implements ToolExecutor {
    /**
     * 工具名常量。
     */
    private static final String TOOL_NAME = "trigger_alarm";

    /**
     * 日志。
     */
    private static final Logger log = LoggerFactory.getLogger(TriggerAlarmExecutor.class);

    /**
     * 参数解析器。
     */
    private final ToolArgumentResolver toolArgumentResolver;
    /**
     * 家属网关分发器。
     */
    private final FamilyGatewayDispatcher familyGatewayDispatcher;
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
     * @param familyGatewayDispatcher 家属网关分发器
     * @param homeAssistantClient HA 客户端
     * @param objectMapper JSON 映射器
     */
    public TriggerAlarmExecutor(
            ToolArgumentResolver toolArgumentResolver,
            FamilyGatewayDispatcher familyGatewayDispatcher,
            HomeAssistantClient homeAssistantClient,
            ObjectMapper objectMapper) {
        this.toolArgumentResolver = toolArgumentResolver;
        this.familyGatewayDispatcher = familyGatewayDispatcher;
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
     * 执行告警动作组合。
     *
     * <p>每个动作的执行结果都通过副作用标签明确表达：
     * <ul>
     *   <li>{@code family_message_sent} - 家属消息发送成功</li>
     *   <li>{@code ha_tts_called} - TTS 播报调用成功</li>
     *   <li>{@code ha_tts_not_available} - HA 未配置，TTS 播报未执行</li>
     *   <li>{@code ha_tts_failed} - HA 已配置但 TTS 调用失败</li>
     *   <li>{@code ha_switch_turned_on} - 开关打开成功</li>
     *   <li>{@code ha_switch_not_available} - HA 未配置，开关操作未执行</li>
     *   <li>{@code ha_switch_failed} - HA 已配置但开关操作失败</li>
     * </ul>
     *
     * @param request 工具执行请求
     * @return 执行结果与副作用列表
     */
    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        TriggerAlarmArgs args = toolArgumentResolver.resolve(request.tool().args(), TriggerAlarmArgs.class);
        List<ToolSideEffect> sideEffects = new ArrayList<>();
        boolean haAvailable = homeAssistantClient.isConfigured();

        if (args.familyMessage() != null && !args.familyMessage().isBlank()) {
            familyGatewayDispatcher.sendMessage(args.provider(), args.familyTarget(), args.familyMessage());
            sideEffects.add(new ToolSideEffect("family_message_sent", null));
            log.info("告警家属消息已发送: provider={}, target={}", args.provider(), args.familyTarget());
        }

        if (args.ttsMessage() != null && !args.ttsMessage().isBlank()) {
            if (!haAvailable) {
                log.warn("HA 未配置，TTS 播报未执行: ttsMessage={}", args.ttsMessage());
                sideEffects.add(new ToolSideEffect("ha_tts_not_available", null));
            } else {
                ObjectNode ttsData = objectMapper.createObjectNode();
                ttsData.put("message", args.ttsMessage());
                if (args.mediaPlayerEntityId() != null && !args.mediaPlayerEntityId().isBlank()) {
                    ttsData.put("media_player_entity_id", args.mediaPlayerEntityId());
                }
                boolean actualCall = homeAssistantClient.callService(
                        "tts", "speak", args.ttsEntityId(), null, ttsData);
                if (actualCall) {
                    sideEffects.add(new ToolSideEffect("ha_tts_called", null));
                    log.info("TTS 播报已触发: entity={}, message={}", args.ttsEntityId(), args.ttsMessage());
                } else {
                    sideEffects.add(new ToolSideEffect("ha_tts_failed", null));
                    log.warn("TTS 播报调用失败: entity={}, message={}", args.ttsEntityId(), args.ttsMessage());
                }
            }
        }

        if (args.switchEntityId() != null && !args.switchEntityId().isBlank()) {
            if (!haAvailable) {
                log.warn("HA 未配置，开关操作未执行: switchEntityId={}", args.switchEntityId());
                sideEffects.add(new ToolSideEffect("ha_switch_not_available", null));
            } else {
                boolean actualCall = homeAssistantClient.callService(
                        "switch", "turn_on", args.switchEntityId(), null, null);
                if (actualCall) {
                    sideEffects.add(new ToolSideEffect("ha_switch_turned_on", null));
                    log.info("告警开关已打开: entity={}", args.switchEntityId());
                } else {
                    sideEffects.add(new ToolSideEffect("ha_switch_failed", null));
                    log.warn("告警开关操作失败: entity={}", args.switchEntityId());
                }
            }
        }

        if (sideEffects.isEmpty()) {
            throw new IllegalArgumentException("trigger_alarm 至少需要一种动作：familyMessage、ttsMessage、switchEntityId");
        }

        return new ToolExecutionOutcome(
                objectMapper.valueToTree(new AlarmResult(args.reason(), args.level(), sideEffects.size())),
                sideEffects);
    }

    /**
     * 告警执行结果。
     *
     * @param reason 告警原因
     * @param level 告警级别
     * @param actionCount 实际执行动作数
     */
    private record AlarmResult(
            String reason,
            String level,
            int actionCount) {
    }
}
