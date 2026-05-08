package com.elderlycare.integration;

import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

/**
 * 家属消息网关分发器。
 *
 * <p>系统可能同时存在多个家属消息通道，因此需要在工具执行时根据 provider
 * 动态选择具体客户端。若调用方未显式指定 provider，则使用配置中的默认值。
 */
@Component
public class FamilyGatewayDispatcher {
    /**
     * 默认 provider。
     */
    private final String defaultProvider;
    /**
     * provider 到客户端的映射。
     */
    private final Map<String, FamilyGatewayClient> clientMap;

    /**
     * @param defaultProvider 默认 provider
     * @param clients 所有家属消息客户端
     */
    public FamilyGatewayDispatcher(
            @Value("${family-gateway.provider:dingtalk}") String defaultProvider,
            List<FamilyGatewayClient> clients) {
        this.defaultProvider = defaultProvider;
        this.clientMap = new LinkedHashMap<>();
        for (FamilyGatewayClient client : clients) {
            this.clientMap.put(client.provider(), client);
        }
    }

    /**
     * 按 provider 发送消息。
     *
     * @param provider 指定 provider，可为空
     * @param target 目标 ID
     * @param message 消息正文
     */
    public void sendMessage(String provider, String target, String message) {
        String resolvedProvider = (provider == null || provider.isBlank()) ? defaultProvider : provider;
        FamilyGatewayClient client = clientMap.get(resolvedProvider);
        if (client == null) {
            throw new IllegalArgumentException("未注册的家属消息 provider: " + resolvedProvider);
        }
        client.sendMessage(target, message);
    }
}
