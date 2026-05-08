package com.elderlycare.service;

import com.elderlycare.model.ConversationMessage;
import com.elderlycare.model.KnowledgeChunk;
import com.elderlycare.model.MemoryFact;
import com.elderlycare.model.VectorMeta;
import com.elderlycare.repository.ConversationRepository;
import com.elderlycare.repository.KnowledgeChunkRepository;
import com.elderlycare.repository.MemoryFactRepository;
import com.elderlycare.repository.VectorMetaRepository;
import jakarta.annotation.PostConstruct;
import jakarta.annotation.PreDestroy;
import java.util.List;
import java.util.Objects;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Service
public class RagAsyncIndexingService {
    private static final String EMBEDDING_MODEL_ID = "bge_small_zh_v15";
    private static final int EMBEDDING_DIM = 768;

    private final ConversationRepository conversationRepository;
    private final MemoryFactRepository memoryFactRepository;
    private final KnowledgeChunkRepository knowledgeChunkRepository;
    private final VectorMetaRepository vectorMetaRepository;
    private final ModelServiceClient modelServiceClient;
    private final RagVectorIndexService ragVectorIndexService;
    private final boolean vectorEnabled;
    private final boolean asyncIndexingEnabled;
    private final BlockingQueue<IndexTask> queue = new LinkedBlockingQueue<>();
    private volatile boolean running = true;
    private Thread workerThread;

    public RagAsyncIndexingService(
            ConversationRepository conversationRepository,
            MemoryFactRepository memoryFactRepository,
            KnowledgeChunkRepository knowledgeChunkRepository,
            VectorMetaRepository vectorMetaRepository,
            ModelServiceClient modelServiceClient,
            RagVectorIndexService ragVectorIndexService,
            @Value("${rag.vector-enabled:true}") boolean vectorEnabled,
            @Value("${rag.async-indexing-enabled:true}") boolean asyncIndexingEnabled) {
        this.conversationRepository = conversationRepository;
        this.memoryFactRepository = memoryFactRepository;
        this.knowledgeChunkRepository = knowledgeChunkRepository;
        this.vectorMetaRepository = vectorMetaRepository;
        this.modelServiceClient = modelServiceClient;
        this.ragVectorIndexService = ragVectorIndexService;
        this.vectorEnabled = vectorEnabled;
        this.asyncIndexingEnabled = asyncIndexingEnabled;
    }

    @PostConstruct
    public void start() {
        if (!vectorEnabled || !asyncIndexingEnabled) {
            return;
        }
        workerThread = new Thread(this::runLoop, "rag-async-indexer");
        workerThread.setDaemon(true);
        workerThread.start();
        enqueuePending();
    }

    @PreDestroy
    public void stop() {
        running = false;
        if (workerThread != null) {
            workerThread.interrupt();
        }
    }

    public void enqueueConversationMessage(long messageId) {
        if (!vectorEnabled || !asyncIndexingEnabled) {
            return;
        }
        queue.offer(new IndexTask(IndexTaskType.MESSAGE, messageId));
    }

    public void enqueueMemoryFact(long factId) {
        if (!vectorEnabled || !asyncIndexingEnabled) {
            return;
        }
        queue.offer(new IndexTask(IndexTaskType.MEMORY_FACT, factId));
    }

    public void enqueueKnowledgeChunk(long chunkId) {
        if (!vectorEnabled || !asyncIndexingEnabled) {
            return;
        }
        queue.offer(new IndexTask(IndexTaskType.KNOWLEDGE_CHUNK, chunkId));
    }

    public void enqueuePending() {
        if (!vectorEnabled || !asyncIndexingEnabled) {
            return;
        }
        for (ConversationMessage message : conversationRepository.findPendingMessages(256)) {
            queue.offer(new IndexTask(IndexTaskType.MESSAGE, message.id()));
        }
        for (MemoryFact fact : memoryFactRepository.findPending(256)) {
            queue.offer(new IndexTask(IndexTaskType.MEMORY_FACT, fact.id()));
        }
        for (KnowledgeChunk chunk : knowledgeChunkRepository.findPending(256)) {
            queue.offer(new IndexTask(IndexTaskType.KNOWLEDGE_CHUNK, chunk.id()));
        }
    }

    private void runLoop() {
        long lastRecoverySweepMs = 0L;
        while (running) {
            try {
                IndexTask task = queue.poll(1, TimeUnit.SECONDS);
                if (task != null) {
                    process(task);
                }
                long nowMs = System.currentTimeMillis();
                if (queue.isEmpty() && nowMs - lastRecoverySweepMs >= 2_000L) {
                    enqueuePending();
                    lastRecoverySweepMs = nowMs;
                }
            } catch (InterruptedException e) {
                if (!running) {
                    Thread.currentThread().interrupt();
                    return;
                }
            } catch (Exception ignored) {
            }
        }
    }

    private void process(IndexTask task) {
        switch (task.type()) {
            case MESSAGE -> processMessage(task.recordId());
            case MEMORY_FACT -> processMemoryFact(task.recordId());
            case KNOWLEDGE_CHUNK -> processKnowledgeChunk(task.recordId());
        }
    }

    private void processMessage(long messageId) {
        ConversationMessage message = conversationRepository.findMessageById(messageId);
        if (message == null || blank(message.content())) {
            return;
        }
        VectorMeta meta = null;
        try {
            meta = vectorMetaRepository.ensurePending("message", messageId, "memory", EMBEDDING_MODEL_ID, EMBEDDING_DIM);
            float[] vector = embedOne(message.content());
            ragVectorIndexService.addMemoryItem(new RagVectorItem(meta.vectorLabel(), vector));
            vectorMetaRepository.updateStatus(meta.vectorLabel(), "ready");
            conversationRepository.updateEmbeddingStatus(messageId, "ready");
        } catch (Exception e) {
            if (meta != null) {
                vectorMetaRepository.updateStatus(meta.vectorLabel(), "failed");
            }
            conversationRepository.updateEmbeddingStatus(messageId, "failed");
        }
    }

    private void processMemoryFact(long factId) {
        MemoryFact fact = memoryFactRepository.findById(factId);
        if (fact == null || blank(fact.content())) {
            return;
        }
        VectorMeta meta = null;
        try {
            meta = vectorMetaRepository.ensurePending("memory_fact", factId, "memory", EMBEDDING_MODEL_ID, EMBEDDING_DIM);
            float[] vector = embedOne(fact.content());
            ragVectorIndexService.addMemoryItem(new RagVectorItem(meta.vectorLabel(), vector));
            vectorMetaRepository.updateStatus(meta.vectorLabel(), "ready");
            memoryFactRepository.updateEmbeddingStatus(factId, "ready");
        } catch (Exception e) {
            if (meta != null) {
                vectorMetaRepository.updateStatus(meta.vectorLabel(), "failed");
            }
            memoryFactRepository.updateEmbeddingStatus(factId, "failed");
        }
    }

    private void processKnowledgeChunk(long chunkId) {
        KnowledgeChunk chunk = knowledgeChunkRepository.findById(chunkId);
        if (chunk == null || blank(chunk.content())) {
            return;
        }
        VectorMeta meta = null;
        try {
            meta = vectorMetaRepository.ensurePending("knowledge_chunk", chunkId, "knowledge", EMBEDDING_MODEL_ID, EMBEDDING_DIM);
            float[] vector = embedOne(chunk.content());
            ragVectorIndexService.addKnowledgeItem(new RagVectorItem(meta.vectorLabel(), vector));
            vectorMetaRepository.updateStatus(meta.vectorLabel(), "ready");
            knowledgeChunkRepository.updateEmbeddingStatus(chunkId, "ready");
        } catch (Exception e) {
            if (meta != null) {
                vectorMetaRepository.updateStatus(meta.vectorLabel(), "failed");
            }
            knowledgeChunkRepository.updateEmbeddingStatus(chunkId, "failed");
        }
    }

    private float[] embedOne(String text) {
        List<float[]> embeddings = modelServiceClient.embedTexts(EMBEDDING_MODEL_ID, List.of(text));
        float[] vector = embeddings.isEmpty() ? null : embeddings.get(0);
        if (vector == null) {
            throw new IllegalStateException("empty embedding");
        }
        return vector;
    }

    private boolean blank(String text) {
        return Objects.toString(text, "").isBlank();
    }

    private enum IndexTaskType {
        MESSAGE,
        MEMORY_FACT,
        KNOWLEDGE_CHUNK
    }

    private record IndexTask(IndexTaskType type, long recordId) {
    }
}
