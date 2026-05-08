package com.elderlycare.model;

import java.time.LocalDateTime;

public record KnowledgeChunk(
        long id,
        String title,
        String category,
        String content,
        String sourceUri,
        String tagsJson,
        String embeddingModelId,
        String embeddingStatus,
        String summaryText,
        LocalDateTime createdAt,
        LocalDateTime updatedAt) {
}
