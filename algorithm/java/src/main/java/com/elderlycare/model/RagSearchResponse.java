package com.elderlycare.model;

import java.util.List;

public record RagSearchResponse(
        String scope,
        List<RagContextCard> cards) {
}
