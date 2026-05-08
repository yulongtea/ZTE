package com.elderlycare.dto;

import jakarta.validation.constraints.Max;
import jakarta.validation.constraints.Min;
import jakarta.validation.constraints.NotBlank;
import jakarta.validation.constraints.NotNull;
import java.util.List;

public record RagSearchRequest(
        @NotNull(message = "userId 不能为空")
        Long userId,

        Long sessionId,

        @NotBlank(message = "query 不能为空")
        String query,

        String scope,

        @Min(value = 1, message = "limit 最少为 1")
        @Max(value = 6, message = "limit 最大为 6")
        Integer limit,

        List<Float> queryVector) {
}
