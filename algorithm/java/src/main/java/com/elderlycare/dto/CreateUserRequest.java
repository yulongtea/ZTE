package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

/**
 * 创建用户请求。
 *
 * <p>这里直接对 role 做白名单校验，
 * 可以在请求进入 service 前就拦掉明显非法的数据。
 *
 * @param username 用户名，用于唯一标识或展示
 * @param role 用户角色，当前允许 elderly、family 或 admin
 */
public record CreateUserRequest(
        @NotBlank(message = "username 不能为空")
        String username,

        @NotBlank(message = "role 不能为空")
        @Pattern(regexp = "elderly|family|admin", message = "role 只允许 elderly、family 或 admin")
        String role) {
}
