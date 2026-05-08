package com.elderlycare.agent.executor;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.ToolExecutionOutcome;

/**
 * 工具执行器统一接口。
 *
 * <p>每个工具执行器只负责一个白名单工具，避免出现“大而全”的条件分支服务。
 * 具体业务编排和幂等控制不放在执行器里，而是由外层 orchestrator 统一处理。
 */
public interface ToolExecutor {
    /**
     * 返回当前执行器负责的工具名。
     *
     * @return 工具名
     */
    String toolName();

    /**
     * 执行工具。
     *
     * @param request 工具执行请求
     * @return 执行结果与副作用描述
     */
    ToolExecutionOutcome execute(AgentToolExecutionRequest request);
}
