package com.elderlycare.model;

import java.time.LocalDateTime;

/**
 * 用户基础信息模型。
 *
 * <p>这里不直接暴露数据库行对象，而是定义一个清晰的领域对象，
 * 方便后续在 service 层扩展更多业务字段而不把 SQL 细节泄漏到 controller。
 *
 * @param id 用户主键
 * @param username 用户名
 * @param role 用户角色
 * @param createdAt 创建时间
 */
public record UserProfile(
        long id,
        String username,
        String role,
        LocalDateTime createdAt) {
}
