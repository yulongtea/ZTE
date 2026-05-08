package com.elderlycare.integration;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.time.Duration;
import java.util.LinkedHashMap;
import java.util.Map;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.HttpHeaders;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Component;
import org.springframework.web.reactive.function.client.WebClient;
import org.springframework.web.reactive.function.client.WebClientResponseException;

/**
 * Home Assistant 服务调用客户端。
 *
 * <p>该客户端封装对 HA REST API {@code POST /api/services/{domain}/{service}} 的调用。
 * 支持：
 * <ul>
 *   <li>通过配置文件或环境变量 {@code HOME_ASSISTANT_BASE_URL} 设定 HA 地址</li>
 *   <li>通过环境变量 {@code HOME_ASSISTANT_TOKEN} 设定访问令牌</li>
 *   <li>当 HA 不可用时返回 {@code false} 并记录明确的日志</li>
 *   <li>当 HA 可用时执行真实调用并报告成功或失败</li>
 * </ul>
 */
@Component
public class HomeAssistantClient {
    /**
     * 日志。
     */
    private static final Logger log = LoggerFactory.getLogger(HomeAssistantClient.class);

    /**
     * HTTP 客户端。
     */
    private final WebClient webClient;
    /**
     * 请求超时时间。
     */
    private final Duration timeout;
    /**
     * HA 访问 token。
     */
    private final String token;
    /**
     * HA 基础地址（用于日志和诊断）。
     */
    private final String baseUrl;
    /**
     * JSON 对象映射器。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param baseUrl HA 基础地址，支持通过 {@code HOME_ASSISTANT_BASE_URL} 环境变量覆盖
     * @param token 访问 token，支持通过 {@code HOME_ASSISTANT_TOKEN} 环境变量覆盖
     * @param timeoutMs 超时毫秒数
     * @param objectMapper JSON 映射器
     */
    public HomeAssistantClient(
            @Value("${home-assistant.base-url}") String baseUrl,
            @Value("${home-assistant.token:}") String token,
            @Value("${home-assistant.timeout-ms:5000}") long timeoutMs,
            ObjectMapper objectMapper) {
        this.baseUrl = baseUrl;
        this.token = token;
        this.timeout = Duration.ofMillis(timeoutMs);
        this.objectMapper = objectMapper;
        this.webClient = WebClient.builder().baseUrl(baseUrl).build();

        if (!isConfigured()) {
            log.info("Home Assistant 未配置 (缺少 token)。"
                    + "设备控制和告警动作将返回明确未执行状态。"
                    + "请设置 HOME_ASSISTANT_TOKEN 环境变量以启用真实 HA 调用。"
                    + "当前 baseUrl={}", baseUrl);
        } else {
            log.info("Home Assistant 已配置，baseUrl={}", baseUrl);
        }
    }

    /**
     * 调用 HA 服务。
     *
     * <p>当 HA 未配置（缺少 token）时直接返回 {@code false}。
     * 当 HA 已配置时发起真实 HTTP 调用，根据响应状态返回成功或失败。
     *
     * @param domain 服务域
     * @param service 服务名
     * @param targetEntityId 目标实体 ID，可为空
     * @param targetDeviceId 目标设备 ID，可为空
     * @param serviceData 服务数据，可为空
     * @return {@code true} 表示调用成功；{@code false} 表示未配置、调用失败或超时
     */
    public boolean callService(
            String domain,
            String service,
            String targetEntityId,
            String targetDeviceId,
            JsonNode serviceData) {
        if (!isConfigured()) {
            log.warn("HA 未配置，跳过服务调用: domain={}, service={}, entity={}", domain, service, targetEntityId);
            return false;
        }

        Map<String, Object> body = new LinkedHashMap<>();
        if (targetEntityId != null && !targetEntityId.isBlank()) {
            body.put("entity_id", targetEntityId);
        }
        if (targetDeviceId != null && !targetDeviceId.isBlank()) {
            body.put("device_id", targetDeviceId);
        }
        if (serviceData != null && !serviceData.isNull()) {
            body.putAll(objectMapper.convertValue(serviceData, Map.class));
        }

        try {
            webClient.post()
                    .uri("/api/services/{domain}/{service}", domain, service)
                    .header(HttpHeaders.AUTHORIZATION, "Bearer " + token)
                    .contentType(MediaType.APPLICATION_JSON)
                    .bodyValue(body)
                    .retrieve()
                    .toBodilessEntity()
                    .block(timeout);
            log.info("HA 服务调用成功: domain={}, service={}, entity={}", domain, service, targetEntityId);
            return true;
        } catch (WebClientResponseException ex) {
            log.error("HA 服务调用失败 (HTTP {}): domain={}, service={}, entity={}, body={}",
                    ex.getStatusCode(), domain, service, targetEntityId, ex.getResponseBodyAsString());
            return false;
        } catch (Exception ex) {
            log.error("HA 服务调用异常: domain={}, service={}, entity={}, error={}",
                    domain, service, targetEntityId, ex.getMessage());
            return false;
        }
    }

    /**
     * 检查 HA 是否完成了最基本的访问配置。
     *
     * @return {@code true} 表示 token 已配置
     */
    public boolean isConfigured() {
        return token != null && !token.isBlank();
    }

    /**
     * 获取 HA 基础地址。
     *
     * @return 当前配置的 HA 基础地址
     */
    public String getBaseUrl() {
        return baseUrl;
    }
}
