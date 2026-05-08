package com.elderlycare.model;

import java.time.LocalDateTime;

public record MemoryFact(
        long id,
        long userId,
        Long sessionId,
        String factType,
        String content,
        String sourceKind,
        Long sourceId,
        double importance,
        String tagsJson,
        String embeddingModelId,
        String embeddingStatus,
        String summaryText,
        LocalDateTime createdAt,
        LocalDateTime updatedAt) {
}
