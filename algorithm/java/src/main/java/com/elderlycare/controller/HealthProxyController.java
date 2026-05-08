package com.elderlycare.controller;

import com.elderlycare.service.ModelServiceClient;
import java.util.Map;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 健康检查代理控制器。
 *
 * <p>该控制器提供两类最小接口：
 * - {@code /api/ping}：仅用于确认 Java 服务本身是否可达
 * - {@code /api/model-health}：代理下游模型服务健康状态，方便前端统一从
 * Java 后端侧获取依赖服务状态
 *
 * <p>把模型健康检查收口到 Java 服务层之后，前端无需直接访问其它容器，
 * 也更利于未来追加鉴权、熔断和监控埋点。
 */
@RestController
@RequestMapping(path = "/api", produces = MediaType.APPLICATION_JSON_VALUE)
public class HealthProxyController {
    /**
     * 下游模型服务访问客户端。
     */
    private final ModelServiceClient modelServiceClient;

    /**
     * @param modelServiceClient 负责访问模型服务健康检查接口的客户端
     */
    public HealthProxyController(ModelServiceClient modelServiceClient) {
        this.modelServiceClient = modelServiceClient;
    }

    /**
     * 提供 Java 服务本身的简单存活探针。
     *
     * @return 固定的存活结果，供前端或外部监控快速验证接口可访问
     */
    @GetMapping("/ping")
    public Map<String, Object> ping() {
        return Map.of("status", "ok");
    }

    /**
     * 查询模型服务健康状态。
     *
     * @return 下游模型服务返回的健康信息；如果下游不可用，异常将在 service 层向上抛出
     */
    @GetMapping("/model-health")
    public Map<String, Object> modelHealth() {
        return modelServiceClient.health();
    }
}
