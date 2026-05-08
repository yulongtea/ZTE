package com.elderlycare.integration;

import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;

/**
 * 飞书网关客户端。
 *
 * <p>该客户端面向 `feishu-ha-gateway` 暴露的 HTTP 接口，当前先实现文本消息发送占位能力。
 * 如果后续要支持图片、卡片消息或会话订阅，可以继续在此处扩展。
 */
@Component
public class FeishuGatewayClient implements FamilyGatewayClient {
    /**
     * provider 名称。
     */
    private static final String PROVIDER = "feishu";
    private static final Logger log = LoggerFactory.getLogger(FeishuGatewayClient.class);

    /**
     * WebClient HTTP 客户端。
     */
    private final WebClient webClient;
    /**
     * 请求超时时间。
     */
    private final Duration timeout;
    /**
     * 默认目标。
     */
    private final String defaultTarget;
    /**
     * 占位 token。
     */
    private final String token;

    /**
     * @param baseUrl 网关基础地址
     * @param token 网关 token
     * @param defaultTarget 默认目标
     * @param timeoutMs 超时毫秒数
     */
    public FeishuGatewayClient(
            @Value("${family-gateway.feishu.base-url}") String baseUrl,
            @Value("${family-gateway.feishu.token:}") String token,
            @Value("${family-gateway.feishu.default-target:}") String defaultTarget,
            @Value("${family-gateway.feishu.timeout-ms:5000}") long timeoutMs) {
        this.webClient = WebClient.builder().baseUrl(baseUrl).build();
        this.timeout = Duration.ofMillis(timeoutMs);
        this.defaultTarget = defaultTarget;
        this.token = token;
    }

    /**
     * @return 当前 provider 名称
     */
    @Override
    public String provider() {
        return PROVIDER;
    }

    /**
     * 发送飞书消息。
     *
     * @param target 目标 ID
     * @param message 文本消息
     */
    @Override
    public void sendMessage(String target, String message) {
        String resolvedTarget = resolveTarget(target);
        Map<String, Object> body = new LinkedHashMap<>();
        body.put("target", resolvedTarget);
        body.put("message", message);
        if (!token.isBlank()) {
            body.put("token", token);
        }
        log.info("飞书模拟通知已写入: target={}, message={}", resolvedTarget, message);
    }

    /**
     * 解析最终消息目标。
     *
     * @param target 请求目标
     * @return 最终目标
     */
    private String resolveTarget(String target) {
        if (target != null && !target.isBlank()) {
            return target;
        }
        if (defaultTarget != null && !defaultTarget.isBlank()) {
            return defaultTarget;
        }
        return "simulated-feishu-family";
    }
}
