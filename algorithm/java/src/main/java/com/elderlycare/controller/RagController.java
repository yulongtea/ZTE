package com.elderlycare.controller;

import com.elderlycare.dto.CreateKnowledgeChunkRequest;
import com.elderlycare.dto.RagSearchRequest;
import com.elderlycare.model.KnowledgeChunk;
import com.elderlycare.model.RagSearchResponse;
import com.elderlycare.service.RagService;
import jakarta.validation.Valid;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

@RestController
@RequestMapping(path = "/api/rag", produces = MediaType.APPLICATION_JSON_VALUE)
public class RagController {
    private final RagService ragService;

    public RagController(RagService ragService) {
        this.ragService = ragService;
    }

    @PostMapping(path = "/search", consumes = MediaType.APPLICATION_JSON_VALUE)
    public RagSearchResponse search(@Valid @RequestBody RagSearchRequest request) {
        return ragService.searchContextCards(
                request.userId(),
                request.sessionId(),
                request.query(),
                request.scope(),
                request.limit() == null ? 3 : request.limit(),
                toVector(request.queryVector()));
    }

    @PostMapping(path = "/knowledge/chunks", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public KnowledgeChunk createKnowledgeChunk(@Valid @RequestBody CreateKnowledgeChunkRequest request) {
        return ragService.createKnowledgeChunk(
                request.title(),
                request.category(),
                request.content(),
                request.sourceUri(),
                request.tagsJson());
    }

    private float[] toVector(java.util.List<Float> values) {
        if (values == null || values.isEmpty()) {
            return null;
        }
        float[] vector = new float[values.size()];
        for (int i = 0; i < values.size(); i++) {
            Float value = values.get(i);
            vector[i] = value == null ? 0f : value;
        }
        return vector;
    }
}
