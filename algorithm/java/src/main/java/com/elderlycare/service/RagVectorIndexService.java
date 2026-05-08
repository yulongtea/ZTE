package com.elderlycare.service;

import com.github.jelmerk.knn.DistanceFunctions;
import com.github.jelmerk.knn.SearchResult;
import com.github.jelmerk.knn.hnsw.HnswIndex;
import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Service
public class RagVectorIndexService {
    private final Path memoryIndexPath;
    private final Path knowledgeIndexPath;
    private final int dimension;
    private final int maxElements;
    private final int m;
    private final int efConstruction;
    private final int ef;

    private HnswIndex<Integer, float[], RagVectorItem, Float> memoryIndex;
    private HnswIndex<Integer, float[], RagVectorItem, Float> knowledgeIndex;
    private boolean memoryIndexLoadFailed;
    private boolean knowledgeIndexLoadFailed;

    public RagVectorIndexService(
            @Value("${hnswlib.memory-index-path}") String memoryIndexPath,
            @Value("${hnswlib.knowledge-index-path}") String knowledgeIndexPath,
            @Value("${hnswlib.dimension}") int dimension,
            @Value("${hnswlib.max-elements}") int maxElements,
            @Value("${hnswlib.m}") int m,
            @Value("${hnswlib.ef-construction}") int efConstruction,
            @Value("${hnswlib.ef}") int ef) {
        this.memoryIndexPath = Path.of(memoryIndexPath);
        this.knowledgeIndexPath = Path.of(knowledgeIndexPath);
        this.dimension = dimension;
        this.maxElements = maxElements;
        this.m = m;
        this.efConstruction = efConstruction;
        this.ef = ef;
    }

    public synchronized void replaceMemoryIndex(List<RagVectorItem> items) {
        this.memoryIndex = buildIndex(items);
        save(memoryIndexPath, this.memoryIndex);
        this.memoryIndexLoadFailed = false;
    }

    public synchronized void replaceKnowledgeIndex(List<RagVectorItem> items) {
        this.knowledgeIndex = buildIndex(items);
        save(knowledgeIndexPath, this.knowledgeIndex);
        this.knowledgeIndexLoadFailed = false;
    }

    public synchronized void addMemoryItem(RagVectorItem item) {
        ensureLoaded();
        if (memoryIndex == null) {
            memoryIndex = buildIndex(new ArrayList<>());
        }
        if (item.vector() == null || item.vector().length != dimension) {
            return;
        }
        memoryIndex.add(item);
        save(memoryIndexPath, memoryIndex);
        memoryIndexLoadFailed = false;
    }

    public synchronized void addKnowledgeItem(RagVectorItem item) {
        ensureLoaded();
        if (knowledgeIndex == null) {
            knowledgeIndex = buildIndex(new ArrayList<>());
        }
        if (item.vector() == null || item.vector().length != dimension) {
            return;
        }
        knowledgeIndex.add(item);
        save(knowledgeIndexPath, knowledgeIndex);
        knowledgeIndexLoadFailed = false;
    }

    public synchronized List<SearchResult<RagVectorItem, Float>> searchMemory(float[] query, int limit) {
        ensureLoaded();
        if (memoryIndex == null || memoryIndex.size() == 0) {
            return List.of();
        }
        return memoryIndex.findNearest(query, limit);
    }

    public synchronized List<SearchResult<RagVectorItem, Float>> searchKnowledge(float[] query, int limit) {
        ensureLoaded();
        if (knowledgeIndex == null || knowledgeIndex.size() == 0) {
            return List.of();
        }
        return knowledgeIndex.findNearest(query, limit);
    }

    public synchronized IndexState memoryState() {
        ensureLoaded();
        return new IndexState(
                memoryIndexPath,
                Files.exists(memoryIndexPath),
                memoryIndex == null ? 0 : memoryIndex.size(),
                memoryIndexLoadFailed);
    }

    public synchronized IndexState knowledgeState() {
        ensureLoaded();
        return new IndexState(
                knowledgeIndexPath,
                Files.exists(knowledgeIndexPath),
                knowledgeIndex == null ? 0 : knowledgeIndex.size(),
                knowledgeIndexLoadFailed);
    }

    private void ensureLoaded() {
        if (memoryIndex == null) {
            LoadedIndex loaded = load(memoryIndexPath);
            memoryIndex = loaded.index();
            memoryIndexLoadFailed = loaded.loadFailed();
        }
        if (knowledgeIndex == null) {
            LoadedIndex loaded = load(knowledgeIndexPath);
            knowledgeIndex = loaded.index();
            knowledgeIndexLoadFailed = loaded.loadFailed();
        }
    }

    private HnswIndex<Integer, float[], RagVectorItem, Float> buildIndex(List<RagVectorItem> items) {
        HnswIndex<Integer, float[], RagVectorItem, Float> index = HnswIndex
                .newBuilder(dimension, DistanceFunctions.FLOAT_COSINE_DISTANCE, maxElements)
                .withM(m)
                .withEfConstruction(efConstruction)
                .withEf(ef)
                .build();
        for (RagVectorItem item : items) {
            if (item.vector() == null || item.vector().length != dimension) {
                continue;
            }
            index.add(item);
        }
        return index;
    }

    private void save(Path path, HnswIndex<Integer, float[], RagVectorItem, Float> index) {
        try {
            Files.createDirectories(path.getParent());
            try (OutputStream outputStream = Files.newOutputStream(path)) {
                index.save(outputStream);
            }
        } catch (IOException e) {
            throw new RuntimeException("failed to save hnsw index: " + path, e);
        }
    }

    private LoadedIndex load(Path path) {
        if (!Files.exists(path)) {
            return new LoadedIndex(buildIndex(new ArrayList<>()), false);
        }
        try {
            return new LoadedIndex(HnswIndex.load(path), false);
        } catch (Exception e) {
            return new LoadedIndex(buildIndex(new ArrayList<>()), true);
        }
    }

    private record LoadedIndex(HnswIndex<Integer, float[], RagVectorItem, Float> index, boolean loadFailed) {
    }

    public record IndexState(Path path, boolean fileExists, int size, boolean loadFailed) {
    }
}
