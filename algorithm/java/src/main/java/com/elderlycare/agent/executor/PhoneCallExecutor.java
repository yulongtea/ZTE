package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.service.ToolArgumentResolver;
import com.elderlycare.integration.HomeAssistantClient;
import com.elderlycare.model.EmergencyContact;
import com.elderlycare.repository.EmergencyContactRepository;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.stereotype.Component;

/**
 * 电话拨打执行器。
 *
 * <p>当联系人参数为空时，自动从 emergency_contact 表中查询用户的首要联系人填充。
 */
@Component
public class PhoneCallExecutor implements ToolExecutor {
    private static final String TOOL_NAME = "phone_call";
    private static final Logger log = LoggerFactory.getLogger(PhoneCallExecutor.class);

    private final ToolArgumentResolver toolArgumentResolver;
    private final HomeAssistantClient homeAssistantClient;
    private final EmergencyContactRepository emergencyContactRepository;
    private final ObjectMapper objectMapper;

    public PhoneCallExecutor(
            ToolArgumentResolver toolArgumentResolver,
            HomeAssistantClient homeAssistantClient,
            EmergencyContactRepository emergencyContactRepository,
            ObjectMapper objectMapper) {
        this.toolArgumentResolver = toolArgumentResolver;
        this.homeAssistantClient = homeAssistantClient;
        this.emergencyContactRepository = emergencyContactRepository;
        this.objectMapper = objectMapper;
    }

    @Override
    public String toolName() {
        return TOOL_NAME;
    }

    @Override
    public ToolExecutionOutcome execute(AgentToolExecutionRequest request) {
        JsonNode argsNode = request.tool().args();
        String contactName = argsNode.has("contactName") ? argsNode.get("contactName").asText("") : "";
        String contactPhone = argsNode.has("contactPhone") ? argsNode.get("contactPhone").asText("") : "";
        String relationship = argsNode.has("relationship") ? argsNode.get("relationship").asText("") : "";

        // Auto-resolve from emergency contacts when arguments are empty
        if (contactName.isBlank() || contactPhone.isBlank()) {
            long userId = request.userId();
            List<EmergencyContact> contacts = emergencyContactRepository.findByUserId(userId);
            if (!contacts.isEmpty()) {
                EmergencyContact primary = contacts.get(0);
                if (contactName.isBlank()) {
                    contactName = primary.contactName();
                }
                if (contactPhone.isBlank()) {
                    contactPhone = primary.contactPhone();
                }
                if (relationship.isBlank()) {
                    relationship = primary.relationship();
                }
                log.info("Auto-resolved phone_call contact from DB: {} ({})", contactName, contactPhone);
            }
        }

        List<ToolSideEffect> sideEffects = new ArrayList<>();

        if (!homeAssistantClient.isConfigured()) {
            log.info("电话网关未配置，写入前端模拟拨号记录: {} ({})", contactName, contactPhone);
            ObjectNode result = objectMapper.createObjectNode();
            result.put("contactName", contactName);
            result.put("contactPhone", contactPhone);
            result.put("relationship", relationship);
            result.put("dialed", true);
            result.put("simulated", true);
            result.put("haAvailable", false);
            result.put("message", String.format(
                    "已在前端模拟拨号面板记录：正在呼叫%s(%s)，电话 %s。",
                    contactName,
                    relationship,
                    contactPhone));
            sideEffects.add(new ToolSideEffect("phone_call_simulated", null));
            return new ToolExecutionOutcome(result, sideEffects);
        }

        ObjectNode serviceData = objectMapper.createObjectNode();
        serviceData.put("contact_name", contactName);
        serviceData.put("contact_phone", contactPhone);
        if (!relationship.isBlank()) {
            serviceData.put("relationship", relationship);
        }

        boolean actualCall = homeAssistantClient.callService(
                "script", "phone_call", null, null, serviceData);

        ObjectNode result = objectMapper.createObjectNode();
        result.put("contactName", contactName);
        result.put("contactPhone", contactPhone);
        result.put("relationship", relationship);
        result.put("dialed", actualCall);
        result.put("message", String.format("正在为您拨打%s的电话 %s...",
                contactName, contactPhone));

        if (actualCall) {
            sideEffects.add(new ToolSideEffect("phone_call_initiated", null));
        } else {
            sideEffects.add(new ToolSideEffect("phone_call_failed", null));
        }

        return new ToolExecutionOutcome(result, sideEffects);
    }
}
