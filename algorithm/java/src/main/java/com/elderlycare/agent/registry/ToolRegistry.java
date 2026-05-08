package com.elderlycare.agent.registry;

import com.elderlycare.agent.executor.ToolExecutor;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import org.springframework.stereotype.Component;

/**
 * 工具注册表。
 *
 * <p>该组件在应用启动时收集所有 `ToolExecutor` Bean，并建立“工具名 -> 执行器”的白名单映射。
 * 统一入口只能执行这里显式注册的工具，避免 Python 或模型输出透传任意未知动作。
 */
@Component
public class ToolRegistry {
    /**
     * 工具到执行器的注册映射。
     */
    private final Map<String, ToolExecutor> executorMap;

    /**
     * @param executors 容器内所有工具执行器
     */
    public ToolRegistry(List<ToolExecutor> executors) {
        this.executorMap = new LinkedHashMap<>();
        for (ToolExecutor executor : executors) {
            this.executorMap.put(executor.toolName(), executor);
        }
    }

    /**
     * 按工具名查找执行器。
     *
     * @param toolName 工具名
     * @return 执行器查询结果
     */
    public Optional<ToolExecutor> find(String toolName) {
        return Optional.ofNullable(executorMap.get(toolName));
    }
}
