package com.elderlycare.dto;

/**
 * 会话创建请求。
 *
 * <p>当前阶段不需要额外字段，但仍保留独立 DTO，
 * 这样后续加入来源设备、会话标签、场景类型时不需要破坏接口签名。
 */
public record CreateSessionRequest() {
}
