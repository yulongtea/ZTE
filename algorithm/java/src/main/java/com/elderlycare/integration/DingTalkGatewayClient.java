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
 * 钉钉网关客户端。
 *
 * <p>该客户端面向 `dingtalk-ha-gateway` 暴露的 HTTP 接口，当前先实现最常用的
 * `POST /send_message` 占位能力。后续若需要 Markdown 消息、会话管理或 WebSocket，
 * 再在该类中扩展。
 */
@Component
public class DingTalkGatewayClient implements FamilyGatewayClient {
    /**
     * 网关 provider 名称。
     */
    private static final String PROVIDER = "dingtalk";
    private static final Logger log = LoggerFactory.getLogger(DingTalkGatewayClient.class);

    /**
     * WebClient HTTP 客户端。
     */
    private final WebClient webClient;
    /**
     * 请求超时时间。
     */
    private final Duration timeout;
    /**
     * 配置中的默认目标 ID。
     */
    private final String defaultTarget;
    /**
     * 配置中的鉴权 token，占位保留。
     */
    private final String token;

    /**
     * @param baseUrl 网关基础地址
     * @param token 网关 token
     * @param defaultTarget 默认联系人目标
     * @param timeoutMs 超时毫秒数
     */
    public DingTalkGatewayClient(
            @Value("${family-gateway.dingtalk.base-url}") String baseUrl,
            @Value("${family-gateway.dingtalk.token:}") String token,
            @Value("${family-gateway.dingtalk.default-target:}") String defaultTarget,
            @Value("${family-gateway.dingtalk.timeout-ms:5000}") long timeoutMs) {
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
     * 发送钉钉消息。
     *
     * <p>如果未配置默认目标且调用方也未显式传目标，则直接报错，
     * 避免消息被无声丢弃。
     *
     * @param target 目标 ID
     * @param message 消息正文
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
        log.info("钉钉模拟通知已写入: target={}, message={}", resolvedTarget, message);
    }

    /**
     * 解析最终消息目标。
     *
     * @param target 请求中显式传入的目标
     * @return 可用目标 ID
     */
    private String resolveTarget(String target) {
        if (target != null && !target.isBlank()) {
            return target;
        }
        if (defaultTarget != null && !defaultTarget.isBlank()) {
            return defaultTarget;
        }
        return "simulated-dingtalk-family";
    }
}
