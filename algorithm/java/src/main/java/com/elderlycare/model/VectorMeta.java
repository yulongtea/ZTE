package com.elderlycare.model;

import java.time.LocalDateTime;

public record VectorMeta(
        int vectorLabel,
        String sourceType,
        long sourceId,
        String indexType,
        String modelId,
        int dim,
        String status,
        LocalDateTime createdAt,
        LocalDateTime updatedAt) {
}
