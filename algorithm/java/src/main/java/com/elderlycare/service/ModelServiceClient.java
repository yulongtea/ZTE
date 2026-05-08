package com.elderlycare.service;

import java.time.Duration;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.http.MediaType;
import org.springframework.stereotype.Service;
import org.springframework.web.reactive.function.client.WebClient;
import reactor.core.publisher.Mono;

/**
 * 模型服务访问客户端。
 *
 * <p>该类屏蔽了下游模型服务的 HTTP 调用细节，当前只实现健康检查能力，
 * 方便首页和演示页统一通过 Java 后端感知模型服务状态。
 *
 * <p>如果后续要接入实际推理调用、超时控制、重试和熔断，也应优先继续在该类扩展。
 */
@Service
public class ModelServiceClient {
    /**
     * Spring WebFlux 提供的轻量 HTTP 客户端。
     */
    private final WebClient webClient;
    /**
     * 访问模型服务时允许阻塞等待的最长时间。
     */
    private final Duration timeout;
    private final int embeddingBatchSize;

    /**
     * @param baseUrl 模型服务基础地址，从配置中注入
     * @param timeoutMs 超时时间，单位毫秒
     */
    public ModelServiceClient(
            @Value("${model-service.base-url}") String baseUrl,
            @Value("${model-service.timeout-ms:5000}") long timeoutMs,
            @Value("${model-service.embedding-batch-size:16}") int embeddingBatchSize) {
        this.webClient = WebClient.builder().baseUrl(baseUrl).build();
        this.timeout = Duration.ofMillis(timeoutMs);
        this.embeddingBatchSize = Math.max(1, embeddingBatchSize);
    }

    /**
     * 调用模型服务健康检查接口。
     *
     * <p>这里仍然返回通用 {@code Map<String, Object>}，目的是先保持和下游返回结构解耦，
     * 避免在项目早期因为健康返回格式变化频繁修改 Java 类型定义。
     *
     * @return 模型服务返回的健康信息
     */
    @SuppressWarnings("unchecked")
    public Map<String, Object> health() {
        Mono<Map> mono = webClient
                .get()
                .uri("/health")
                .accept(MediaType.APPLICATION_JSON)
                .retrieve()
                .bodyToMono(Map.class);
        return (Map<String, Object>) mono.block(timeout);
    }

    @SuppressWarnings("unchecked")
    public List<float[]> embedTexts(String modelId, List<String> texts) {
        if (texts == null || texts.isEmpty()) {
            return List.of();
        }
        if (texts.size() > embeddingBatchSize) {
            List<float[]> merged = new ArrayList<>();
            for (int start = 0; start < texts.size(); start += embeddingBatchSize) {
                int end = Math.min(texts.size(), start + embeddingBatchSize);
                merged.addAll(embedTexts(modelId, texts.subList(start, end)));
            }
            return merged;
        }
        Mono<Map> mono = webClient
                .post()
                .uri("/v1/embedding")
                .contentType(MediaType.APPLICATION_JSON)
                .accept(MediaType.APPLICATION_JSON)
                .bodyValue(Map.of("model_id", modelId, "texts", texts))
                .retrieve()
                .bodyToMono(Map.class);
        Map<String, Object> body = (Map<String, Object>) mono.block(timeout);
        Object embeddings = body == null ? null : body.get("embeddings");
        if (!(embeddings instanceof List<?> embeddingRows)) {
            return List.of();
        }
        List<float[]> result = new ArrayList<>();
        for (Object row : embeddingRows) {
            if (!(row instanceof List<?> numbers)) {
                continue;
            }
            float[] vector = new float[numbers.size()];
            for (int i = 0; i < numbers.size(); i++) {
                Object number = numbers.get(i);
                if (number instanceof Number numericValue) {
                    vector[i] = numericValue.floatValue();
                }
            }
            result.add(vector);
        }
        return result;
    }
}
