package com.elderlycare.dto;

import jakarta.validation.constraints.NotBlank;

public record CreateKnowledgeChunkRequest(
        @NotBlank(message = "title 不能为空")
        String title,

        @NotBlank(message = "category 不能为空")
        String category,

        @NotBlank(message = "content 不能为空")
        String content,

        String sourceUri,

        String tagsJson) {
}
