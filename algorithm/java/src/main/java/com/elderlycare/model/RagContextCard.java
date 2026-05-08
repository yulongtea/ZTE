package com.elderlycare.model;

public record RagContextCard(
        String sourceType,
        long sourceId,
        String title,
        String cardText,
        double score) {
}
