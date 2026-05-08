package com.elderlycare.agent.dto;

/**
 * 工具执行副作用描述。
 *
 * <p>工具执行除了主结果外，往往还会产生可追踪的业务事实，例如创建了一条健康记录、
 * 写入了一条提醒或生成了一条风险事件。把这些副作用显式返回给 Python，
 * 可以减少上游对数据库结构的反向猜测。
 *
 * @param type 副作用类型
 * @param resourceId 受影响资源主键，可为空；例如某些外部通知不一定有内部资源 ID
 */
public record ToolSideEffect(
        String type,
        Long resourceId) {
}
