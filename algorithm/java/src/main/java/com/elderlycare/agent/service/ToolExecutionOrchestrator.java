package com.elderlycare.agent.service;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.AgentToolExecutionResponse;
import com.elderlycare.agent.dto.ToolExecutionError;
import com.elderlycare.agent.dto.ToolExecutionOutcome;
import com.elderlycare.agent.dto.ToolSideEffect;
import com.elderlycare.agent.executor.ToolExecutor;
import com.elderlycare.agent.model.ToolExecutionLog;
import com.elderlycare.agent.registry.ToolRegistry;
import com.elderlycare.agent.repository.AgentEventRepository;
import com.elderlycare.agent.repository.ToolExecutionLogRepository;
import com.elderlycare.service.UserService;
import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.Collections;
import java.util.List;
import java.util.Optional;
import org.springframework.stereotype.Service;

/**
 * 工具执行编排服务。
 *
 * <p>这是统一工具执行入口背后的核心编排层，负责：
 * - 用户存在性校验
 * - 幂等判断
 * - 事件快照落盘
 * - 工具白名单路由
 * - 执行生命周期日志记录
 * - 统一成功/失败响应格式
 *
 * <p>具体业务动作并不在这里实现，而是分发到独立执行器中。
 */
@Service
public class ToolExecutionOrchestrator {
    /**
     * 未知工具错误码。
     */
    private static final String UNKNOWN_TOOL = "UNKNOWN_TOOL";
    /**
     * 工具执行失败错误码。
     */
    private static final String EXECUTION_FAILED = "EXECUTION_FAILED";

    /**
     * 用户服务，用于校验目标用户存在。
     */
    private final UserService userService;
    /**
     * 工具注册表。
     */
    private final ToolRegistry toolRegistry;
    /**
     * 工具执行日志仓储。
     */
    private final ToolExecutionLogRepository toolExecutionLogRepository;
    /**
     * 智能体事件仓储。
     */
    private final AgentEventRepository agentEventRepository;
    /**
     * JSON 对象映射器。
     */
    private final ObjectMapper objectMapper;

    /**
     * @param userService 用户服务
     * @param toolRegistry 工具注册表
     * @param toolExecutionLogRepository 工具执行日志仓储
     * @param agentEventRepository 智能体事件仓储
     * @param objectMapper JSON 对象映射器
     */
    public ToolExecutionOrchestrator(
            UserService userService,
            ToolRegistry toolRegistry,
            ToolExecutionLogRepository toolExecutionLogRepository,
            AgentEventRepository agentEventRepository,
            ObjectMapper objectMapper) {
        this.userService = userService;
        this.toolRegistry = toolRegistry;
        this.toolExecutionLogRepository = toolExecutionLogRepository;
        this.agentEventRepository = agentEventRepository;
        this.objectMapper = objectMapper;
    }

    /**
     * 执行统一工具请求。
     *
     * @param request 工具执行请求
     * @return 标准执行响应
     */
    public AgentToolExecutionResponse execute(AgentToolExecutionRequest request) {
        userService.getUser(request.userId());

        Optional<ToolExecutionLog> existing = toolExecutionLogRepository.findByRequestId(request.requestId());
        if (existing.isPresent()) {
            return buildResponseFromLog(existing.get());
        }

        String eventPayloadJson = writeJson(request.trigger() == null ? null : request.trigger().payload());
        agentEventRepository.createIfAbsent(request, eventPayloadJson);

        ToolExecutionLog pendingLog = toolExecutionLogRepository.createPending(
                request.requestId(),
                request.sessionId(),
                request.userId(),
                request.trigger() == null ? null : request.trigger().type(),
                request.trigger() == null ? null : request.trigger().eventId(),
                request.tool().name(),
                writeJson(request.tool().args()));

        Optional<ToolExecutor> executorOptional = toolRegistry.find(request.tool().name());
        if (executorOptional.isEmpty()) {
            ToolExecutionLog failed = toolExecutionLogRepository.markFailed(
                    pendingLog.id(),
                    UNKNOWN_TOOL,
                    "未注册的工具: " + request.tool().name());
            return buildResponseFromLog(failed);
        }

        try {
            ToolExecutionOutcome outcome = executorOptional.get().execute(request);
            ToolExecutionLog succeeded = toolExecutionLogRepository.markSucceeded(
                    pendingLog.id(),
                    writeJson(outcome.result()),
                    writeJson(outcome.sideEffects()));
            return new AgentToolExecutionResponse(
                    request.requestId(),
                    "succeeded",
                    request.tool().name(),
                    outcome.result(),
                    outcome.sideEffects(),
                    null);
        } catch (IllegalArgumentException ex) {
            ToolExecutionLog failed = toolExecutionLogRepository.markFailed(
                    pendingLog.id(),
                    EXECUTION_FAILED,
                    ex.getMessage());
            return buildResponseFromLog(failed);
        } catch (Exception ex) {
            ToolExecutionLog failed = toolExecutionLogRepository.markFailed(
                    pendingLog.id(),
                    EXECUTION_FAILED,
                    ex.getMessage());
            return buildResponseFromLog(failed);
        }
    }

    /**
     * 根据日志对象重建对外响应。
     *
     * <p>该方法主要用于幂等返回和失败回放场景。
     *
     * @param log 日志对象
     * @return 标准执行响应
     */
    private AgentToolExecutionResponse buildResponseFromLog(ToolExecutionLog log) {
        return new AgentToolExecutionResponse(
                log.requestId(),
                log.status(),
                log.toolName(),
                readJson(log.resultJson()),
                readSideEffects(log.sideEffectsJson()),
                "failed".equals(log.status()) ? new ToolExecutionError(log.errorCode(), log.errorMessage()) : null);
    }

    /**
     * 把任意对象序列化为 JSON 字符串。
     *
     * @param value 原始对象
     * @return JSON 字符串；若对象为空则返回 null
     */
    private String writeJson(Object value) {
        if (value == null) {
            return null;
        }
        try {
            return objectMapper.writeValueAsString(value);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("JSON 序列化失败", ex);
        }
    }

    /**
     * 把 JSON 字符串解析回 {@link JsonNode}。
     *
     * @param value JSON 字符串
     * @return 解析结果；若为空则返回 null
     */
    private JsonNode readJson(String value) {
        if (value == null || value.isBlank()) {
            return null;
        }
        try {
            return objectMapper.readTree(value);
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("JSON 解析失败", ex);
        }
    }

    /**
     * 把副作用 JSON 解析为对象列表。
     *
     * @param value 副作用 JSON
     * @return 副作用列表；若为空则返回空列表
     */
    private List<ToolSideEffect> readSideEffects(String value) {
        if (value == null || value.isBlank()) {
            return Collections.emptyList();
        }
        try {
            return objectMapper.readValue(value, new TypeReference<List<ToolSideEffect>>() {
            });
        } catch (JsonProcessingException ex) {
            throw new IllegalStateException("副作用 JSON 解析失败", ex);
        }
    }
}
