package com.elderlycare.agent.dto;

/**
 * 标准化工具执行错误。
 *
 * <p>该对象只描述工具执行结果中的业务失败，不替代 Spring 的请求级参数校验异常。
 * 也就是说：
 * - 请求体结构错误仍然走 400
 * - 工具执行过程中出现业务失败，则返回正常响应体，状态为 failed
 *
 * @param code 错误码，便于 Python 做稳定分支判断
 * @param message 人类可读错误说明
 */
public record ToolExecutionError(
        String code,
        String message) {
}
