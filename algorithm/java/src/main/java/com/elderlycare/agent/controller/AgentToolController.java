package com.elderlycare.agent.controller;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.AgentToolExecutionResponse;
import com.elderlycare.agent.service.ToolExecutionOrchestrator;
import jakarta.validation.Valid;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * 智能体工具执行控制器。
 *
 * <p>这是 Python 新结构调用 Java 的统一工具入口。
 * 它有意避免暴露大量分散的业务写接口给 Python，而是把所有工具执行都收敛到一个稳定协议。
 *
 * <p>控制器本身只承担协议层职责：
 * - 解析请求体
 * - 触发 Bean Validation
 * - 调用编排服务
 * - 返回标准响应
 */
@RestController
@RequestMapping(path = "/api/agent/tools", produces = MediaType.APPLICATION_JSON_VALUE)
public class AgentToolController {
    /**
     * 工具执行编排服务。
     */
    private final ToolExecutionOrchestrator toolExecutionOrchestrator;

    /**
     * @param toolExecutionOrchestrator 工具执行编排服务
     */
    public AgentToolController(ToolExecutionOrchestrator toolExecutionOrchestrator) {
        this.toolExecutionOrchestrator = toolExecutionOrchestrator;
    }

    /**
     * 执行统一工具请求。
     *
     * @param request 工具执行请求
     * @return 标准工具执行响应
     */
    @PostMapping(path = "/execute", consumes = MediaType.APPLICATION_JSON_VALUE)
    public AgentToolExecutionResponse execute(@Valid @RequestBody AgentToolExecutionRequest request) {
        return toolExecutionOrchestrator.execute(request);
    }
}
