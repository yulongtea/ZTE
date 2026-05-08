package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.Pattern;

public record UpdateUserRequest(
        @NotBlank(message = "username 不能为空")
        String username,

        @NotBlank(message = "role 不能为空")
        @Pattern(regexp = "elderly|family|admin", message = "role 只允许 elderly、family 或 admin")
        String role) {
}
