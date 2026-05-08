package com.elderlycare.service;

import com.elderlycare.model.ConversationMessage;
import com.elderlycare.model.EmergencyContact;
import com.elderlycare.model.HealthRecord;
import com.elderlycare.model.KnowledgeChunk;
import com.elderlycare.model.MemoryFact;
import com.elderlycare.model.MedicationReminder;
import com.elderlycare.model.RagContextCard;
import com.elderlycare.model.RagSearchResponse;
import com.elderlycare.model.VectorMeta;
import com.elderlycare.repository.ConversationRepository;
import com.elderlycare.repository.EmergencyContactRepository;
import com.elderlycare.repository.HealthRecordRepository;
import com.elderlycare.repository.KnowledgeChunkRepository;
import com.elderlycare.repository.MemoryFactRepository;
import com.elderlycare.repository.MedicationReminderRepository;
import com.elderlycare.repository.VectorMetaRepository;
import jakarta.annotation.PreDestroy;
import jakarta.annotation.PostConstruct;
import java.time.Duration;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.atomic.AtomicBoolean;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

@Service
public class RagService {
    private static final String EMBEDDING_MODEL_ID = "bge_small_zh_v15";
    private static final Logger log = LoggerFactory.getLogger(RagService.class);

    private final UserService userService;
    private final ConversationRepository conversationRepository;
    private final MemoryFactRepository memoryFactRepository;
    private final KnowledgeChunkRepository knowledgeChunkRepository;
    private final EmergencyContactRepository emergencyContactRepository;
    private final MedicationReminderRepository medicationReminderRepository;
    private final HealthRecordRepository healthRecordRepository;
    private final ModelServiceClient modelServiceClient;
    private final RagVectorIndexService ragVectorIndexService;
    private final RagAsyncIndexingService ragAsyncIndexingService;
    private final VectorMetaRepository vectorMetaRepository;
    private final boolean vectorEnabled;
    private final int warmupMaxVectors;
    private final AtomicBoolean warmupStopRequested = new AtomicBoolean(false);
    private volatile Thread warmupThread;

    public RagService(
            UserService userService,
            ConversationRepository conversationRepository,
            MemoryFactRepository memoryFactRepository,
            KnowledgeChunkRepository knowledgeChunkRepository,
            EmergencyContactRepository emergencyContactRepository,
            MedicationReminderRepository medicationReminderRepository,
            HealthRecordRepository healthRecordRepository,
            ModelServiceClient modelServiceClient,
            RagVectorIndexService ragVectorIndexService,
            RagAsyncIndexingService ragAsyncIndexingService,
            VectorMetaRepository vectorMetaRepository,
            @Value("${rag.vector-enabled:true}") boolean vectorEnabled,
            @Value("${rag.warmup-max-vectors:768}") int warmupMaxVectors) {
        this.userService = userService;
        this.conversationRepository = conversationRepository;
        this.memoryFactRepository = memoryFactRepository;
        this.knowledgeChunkRepository = knowledgeChunkRepository;
        this.emergencyContactRepository = emergencyContactRepository;
        this.medicationReminderRepository = medicationReminderRepository;
        this.healthRecordRepository = healthRecordRepository;
        this.modelServiceClient = modelServiceClient;
        this.ragVectorIndexService = ragVectorIndexService;
        this.ragAsyncIndexingService = ragAsyncIndexingService;
        this.vectorMetaRepository = vectorMetaRepository;
        this.vectorEnabled = vectorEnabled;
        this.warmupMaxVectors = warmupMaxVectors;
    }

    @PostConstruct
    public void initialize() {
        ensureDefaultKnowledge();
        if (vectorEnabled) {
            VectorReuseAssessment assessment = assessVectorReuse();
            if (assessment.requiresFullRebuild()) {
                if (assessment.totalReadyCount() > warmupMaxVectors) {
                    log.warn(
                            "RAG indexes need repair with ready vectors {} above threshold {}; this is an exception path because persisted bin cannot be reused. {}",
                            assessment.totalReadyCount(),
                            warmupMaxVectors,
                            assessment.summary());
                }
                startVectorWarmup();
            } else {
                log.info(
                        "Reuse persisted RAG indexes without eager rebuild. {}",
                        assessment.summary());
            }
        }
    }

    @PreDestroy
    public void shutdown() {
        warmupStopRequested.set(true);
        Thread thread = warmupThread;
        if (thread != null) {
            thread.interrupt();
        }
    }

    public void onConversationMessageCreated(long sessionId, ConversationMessage message) {
        long userId = conversationRepository.findUserIdBySessionId(sessionId);
        if (userId <= 0 || message.content() == null || message.content().isBlank()) {
            return;
        }
        if (vectorEnabled) {
            ragAsyncIndexingService.enqueueConversationMessage(message.id());
        }
    }

    public void syncStructuredFactsForUser(long userId) {
        userService.getUser(userId);
        memoryFactRepository.deleteByUserId(userId);

        List<EmergencyContact> contacts = emergencyContactRepository.findByUserId(userId);
        for (EmergencyContact contact : contacts) {
            MemoryFact created = memoryFactRepository.create(
                    userId,
                    null,
                    "contact",
                    "用户的紧急联系人是%s，关系是%s，联系电话是%s。".formatted(
                            contact.contactName(),
                            relationshipLabel(contact.relationship()),
                            contact.contactPhone()),
                    "emergency_contact",
                    contact.id(),
                    0.95,
                    "{\"category\":\"contact\"}",
                    EMBEDDING_MODEL_ID,
                    contact.contactName());
            if (vectorEnabled) {
                ragAsyncIndexingService.enqueueMemoryFact(created.id());
            }
        }

        List<MedicationReminder> reminders = medicationReminderRepository.findByUserId(userId);
        for (MedicationReminder reminder : reminders) {
            String category = reminder.drugCategory();
            String medDesc = category != null && !category.isBlank()
                    ? "%s(%s)".formatted(reminder.medicationName(), category)
                    : reminder.medicationName();
            MemoryFact created = memoryFactRepository.create(
                    userId,
                    null,
                    "reminder",
                    "用户有一个用药提醒：%s，剂量%s，时间%s，频率%s。".formatted(
                            medDesc,
                            reminder.dosage(),
                            reminder.reminderTime(),
                            reminder.frequency()),
                    "medication_reminder",
                    reminder.id(),
                    0.88,
                    "{\"category\":\"reminder\"}",
                    EMBEDDING_MODEL_ID,
                    medDesc);
            if (vectorEnabled) {
                ragAsyncIndexingService.enqueueMemoryFact(created.id());
            }
        }

        List<HealthRecord> records = healthRecordRepository.findByUserId(userId);
        for (HealthRecord record : records.stream().limit(6).toList()) {
            MemoryFact created = memoryFactRepository.create(
                    userId,
                    null,
                    "health",
                    "用户最近有一条%s记录：%s，记录时间%s。".formatted(
                            dataTypeLabel(record.dataType()),
                            record.dataValue(),
                            record.recordedAt()),
                    "health_record",
                    record.id(),
                    0.78,
                    "{\"category\":\"health\"}",
                    EMBEDDING_MODEL_ID,
                    record.dataType());
            if (vectorEnabled) {
                ragAsyncIndexingService.enqueueMemoryFact(created.id());
            }
        }
    }

    public KnowledgeChunk createKnowledgeChunk(
            String title,
            String category,
            String content,
            String sourceUri,
            String tagsJson) {
        KnowledgeChunk chunk = knowledgeChunkRepository.create(
                title,
                category,
                content,
                sourceUri,
                tagsJson,
                EMBEDDING_MODEL_ID,
                summarize(content));
        if (vectorEnabled) {
            ragAsyncIndexingService.enqueueKnowledgeChunk(chunk.id());
        }
        return chunk;
    }

    public RagSearchResponse searchContextCards(long userId, Long sessionId, String query, String scope, int limit, float[] suppliedQueryVector) {
        userService.getUser(userId);
        String effectiveScope = normalizeScope(scope);
        List<ScoredCard> cards = new ArrayList<>();
        cards.addAll(directStructuredCards(userId, query));

        if (vectorEnabled) {
            float[] queryVector = suppliedQueryVector;
            if (queryVector == null) {
                List<float[]> embeddings = safeEmbed(List.of(query));
                queryVector = embeddings.isEmpty() ? null : embeddings.get(0);
            }

            if (queryVector != null && includesMemory(effectiveScope)) {
                cards.addAll(searchMemoryCards(queryVector));
            }
            if (queryVector != null && includesKnowledge(effectiveScope)) {
                cards.addAll(searchKnowledgeCards(queryVector));
            }
        } else {
            if (includesMemory(effectiveScope)) {
                cards.addAll(searchMemoryCardsLexical(query));
            }
            if (includesKnowledge(effectiveScope)) {
                cards.addAll(searchKnowledgeCardsLexical(query));
            }
        }

        LinkedHashMap<String, ScoredCard> dedup = new LinkedHashMap<>();
        cards.stream()
                .sorted(Comparator.comparingDouble(ScoredCard::score).reversed())
                .forEach(card -> dedup.putIfAbsent(card.cardText(), card));

        List<RagContextCard> finalCards = dedup.values().stream()
                .sorted(Comparator.comparingDouble(ScoredCard::score).reversed())
                .limit(Math.max(1, Math.min(limit, 3)))
                .map(card -> new RagContextCard(card.sourceType(), card.sourceId(), card.title(), card.cardText(), round(card.score())))
                .toList();
        return new RagSearchResponse(effectiveScope, finalCards);
    }

    public void rebuildAllIndexes() {
        rebuildAllIndexes(false);
    }

    private RebuildStats rebuildAllIndexes(boolean failFast) {
        VectorReuseAssessment assessment = assessVectorReuse();
        RebuildStats memoryStats = assessment.memory().needsFullRebuild()
                ? rebuildMemoryIndex(failFast)
                : RebuildStats.emptyMemory(assessment.memory().readyCount());
        RebuildStats knowledgeStats = assessment.knowledge().needsFullRebuild()
                ? rebuildKnowledgeIndex(failFast)
                : RebuildStats.emptyKnowledge(assessment.knowledge().readyCount());
        return new RebuildStats(
                memoryStats.memoryExpected(),
                memoryStats.memoryBuilt(),
                knowledgeStats.knowledgeExpected(),
                knowledgeStats.knowledgeBuilt());
    }

    private RebuildStats rebuildMemoryIndex(boolean failFast) {
        List<VectorMeta> metas = vectorMetaRepository.findReady("memory", EMBEDDING_MODEL_ID);
        List<String> texts = new ArrayList<>();
        List<Integer> labels = new ArrayList<>();

        for (VectorMeta meta : metas) {
            String text = resolveVectorText(meta);
            if (text == null || text.isBlank()) {
                continue;
            }
            labels.add(meta.vectorLabel());
            texts.add(text);
        }

        List<RagVectorItem> items = buildVectorItems(labels, texts, failFast);
        ragVectorIndexService.replaceMemoryIndex(items);
        return new RebuildStats(texts.size(), items.size(), 0, 0);
    }

    private RebuildStats rebuildKnowledgeIndex(boolean failFast) {
        List<VectorMeta> metas = vectorMetaRepository.findReady("knowledge", EMBEDDING_MODEL_ID);
        List<Integer> labels = new ArrayList<>();
        List<String> texts = new ArrayList<>();
        for (VectorMeta meta : metas) {
            String text = resolveVectorText(meta);
            if (text == null || text.isBlank()) {
                continue;
            }
            labels.add(meta.vectorLabel());
            texts.add(text);
        }
        List<RagVectorItem> items = buildVectorItems(labels, texts, failFast);
        ragVectorIndexService.replaceKnowledgeIndex(items);
        return new RebuildStats(0, 0, texts.size(), items.size());
    }

    private List<RagVectorItem> buildVectorItems(List<Integer> labels, List<String> texts, boolean failFast) {
        if (labels.isEmpty() || texts.isEmpty()) {
            return List.of();
        }
        List<float[]> embeddings = embedTexts(texts, failFast);
        List<RagVectorItem> items = new ArrayList<>();
        for (int i = 0; i < Math.min(labels.size(), embeddings.size()); i++) {
            float[] vector = embeddings.get(i);
            if (vector == null) {
                continue;
            }
            items.add(new RagVectorItem(labels.get(i), vector));
        }
        return items;
    }

    private String resolveVectorText(VectorMeta meta) {
        if (meta == null) {
            return "";
        }
        if ("message".equals(meta.sourceType())) {
            ConversationMessage message = conversationRepository.findMessageById(meta.sourceId());
            return message == null ? "" : message.content();
        }
        if ("memory_fact".equals(meta.sourceType())) {
            MemoryFact fact = memoryFactRepository.findById(meta.sourceId());
            return fact == null ? "" : fact.content();
        }
        if ("knowledge_chunk".equals(meta.sourceType())) {
            KnowledgeChunk chunk = knowledgeChunkRepository.findById(meta.sourceId());
            return chunk == null ? "" : chunk.content();
        }
        return "";
    }

    private List<float[]> safeEmbed(List<String> texts) {
        return embedTexts(texts, false);
    }

    private List<float[]> embedTexts(List<String> texts, boolean failFast) {
        if (!vectorEnabled) {
            return List.of();
        }
        if (texts.isEmpty()) {
            return List.of();
        }
        try {
            return modelServiceClient.embedTexts(EMBEDDING_MODEL_ID, texts);
        } catch (Exception e) {
            if (failFast) {
                throw new IllegalStateException("embedding service unavailable", e);
            }
            return List.of();
        }
    }

    private List<ScoredCard> searchMemoryCards(float[] queryVector) {
        List<com.github.jelmerk.knn.SearchResult<RagVectorItem, Float>> hits = ragVectorIndexService.searchMemory(queryVector, 8);
        if (hits.isEmpty() && assessVectorReuse().memory().needsFullRebuild()) {
            rebuildMemoryIndex(false);
            hits = ragVectorIndexService.searchMemory(queryVector, 8);
        }
        if (hits.isEmpty()) {
            return List.of();
        }

        List<Integer> labels = hits.stream().map(hit -> hit.item().id()).toList();
        Map<Integer, Double> scoreByLabel = new LinkedHashMap<>();
        for (var hit : hits) {
            scoreByLabel.put(hit.item().id(), similarity(hit.distance()));
        }

        List<ScoredCard> cards = new ArrayList<>();
        for (VectorMeta meta : vectorMetaRepository.findByLabels(labels)) {
            double baseScore = scoreByLabel.getOrDefault(meta.vectorLabel(), 0.0);
            if ("message".equals(meta.sourceType())) {
                ConversationMessage message = conversationRepository.findMessageById(meta.sourceId());
                if (message == null) {
                    continue;
                }
                double score = baseScore * recencyBoost(message.createdAt());
                cards.add(new ScoredCard(
                        "message",
                        message.id(),
                        message.role().equals("user") ? "近期对话" : "近期回复",
                        "近期对话提到：“%s”".formatted(summarize(message.content())),
                        score));
                continue;
            }
            if ("memory_fact".equals(meta.sourceType())) {
                MemoryFact fact = memoryFactRepository.findById(meta.sourceId());
                if (fact == null) {
                    continue;
                }
                double score = baseScore * (0.8 + fact.importance() * 0.2);
                cards.add(new ScoredCard(
                        "memory_fact",
                        fact.id(),
                        fact.factType(),
                        summarize(fact.content()),
                        score));
            }
        }
        return cards;
    }

    private List<ScoredCard> searchMemoryCardsLexical(String query) {
        String normalized = normalizeQuery(query);
        if (normalized.isBlank()) {
            return List.of();
        }

        List<ScoredCard> cards = new ArrayList<>();
        for (ConversationMessage message : conversationRepository.findAllMessages()) {
            if (message.content() == null || message.content().isBlank()) {
                continue;
            }
            double score = lexicalScore(normalized, message.content()) * recencyBoost(message.createdAt());
            if (score < 0.18) {
                continue;
            }
            cards.add(new ScoredCard(
                    "message",
                    message.id(),
                    message.role().equals("user") ? "近期对话" : "近期回复",
                    "近期对话提到：“%s”".formatted(summarize(message.content())),
                    score));
        }
        for (MemoryFact fact : memoryFactRepository.findAll()) {
            if (fact.content() == null || fact.content().isBlank()) {
                continue;
            }
            double score = lexicalScore(normalized, fact.content()) * (0.8 + fact.importance() * 0.2);
            if (score < 0.18) {
                continue;
            }
            cards.add(new ScoredCard(
                    "memory_fact",
                    fact.id(),
                    fact.factType(),
                    summarize(fact.content()),
                    score));
        }
        return cards;
    }

    private List<ScoredCard> searchKnowledgeCards(float[] queryVector) {
        List<com.github.jelmerk.knn.SearchResult<RagVectorItem, Float>> hits = ragVectorIndexService.searchKnowledge(queryVector, 6);
        if (hits.isEmpty() && assessVectorReuse().knowledge().needsFullRebuild()) {
            rebuildKnowledgeIndex(false);
            hits = ragVectorIndexService.searchKnowledge(queryVector, 6);
        }
        if (hits.isEmpty()) {
            return List.of();
        }
        List<Integer> labels = hits.stream().map(hit -> hit.item().id()).toList();
        Map<Integer, Double> scoreByLabel = new LinkedHashMap<>();
        for (var hit : hits) {
            scoreByLabel.put(hit.item().id(), similarity(hit.distance()));
        }
        List<ScoredCard> cards = new ArrayList<>();
        for (VectorMeta meta : vectorMetaRepository.findByLabels(labels)) {
            if (!"knowledge_chunk".equals(meta.sourceType())) {
                continue;
            }
            KnowledgeChunk chunk = knowledgeChunkRepository.findById(meta.sourceId());
            if (chunk == null) {
                continue;
            }
            cards.add(new ScoredCard(
                    "knowledge",
                    chunk.id(),
                    chunk.title(),
                    "可参考知识：%s".formatted(summarize(chunk.content())),
                    scoreByLabel.getOrDefault(meta.vectorLabel(), 0.0)));
        }
        return cards;
    }

    private List<ScoredCard> searchKnowledgeCardsLexical(String query) {
        String normalized = normalizeQuery(query);
        if (normalized.isBlank()) {
            return List.of();
        }
        List<ScoredCard> cards = new ArrayList<>();
        for (KnowledgeChunk chunk : knowledgeChunkRepository.findAll()) {
            if (chunk.content() == null || chunk.content().isBlank()) {
                continue;
            }
            double score = lexicalScore(normalized, chunk.content());
            if (score < 0.18) {
                continue;
            }
            cards.add(new ScoredCard(
                    "knowledge",
                    chunk.id(),
                    chunk.title(),
                    "可参考知识：%s".formatted(summarize(chunk.content())),
                    score));
        }
        return cards;
    }

    private List<ScoredCard> directStructuredCards(long userId, String query) {
        String text = query == null ? "" : query;
        List<ScoredCard> cards = new ArrayList<>();

        if (text.matches(".*(女儿|儿子|家属|联系人|打电话|联系).*")) {
            emergencyContactRepository.findByUserId(userId).stream().limit(2).forEach(contact ->
                    cards.add(new ScoredCard(
                            "contact",
                            contact.id(),
                            "联系人",
                            "用户的联系人是%s，关系是%s，电话是%s。".formatted(
                                    contact.contactName(),
                                    relationshipLabel(contact.relationship()),
                                    contact.contactPhone()),
                            0.95)));
        }

        if (text.matches(".*(吃药|药|提醒|服药).*")) {
            medicationReminderRepository.findByUserId(userId).forEach(reminder -> {
                String cat = reminder.drugCategory();
                String medDesc = cat != null && !cat.isBlank()
                        ? "%s(%s)".formatted(reminder.medicationName(), cat)
                        : reminder.medicationName();
                cards.add(new ScoredCard(
                        "reminder",
                        reminder.id(),
                        "用药提醒",
                        "用户有一个用药提醒：%s，时间%s，频率%s。".formatted(
                                medDesc,
                                reminder.reminderTime(),
                                reminder.frequency()),
                        0.7));
            });
        }

        if (text.matches(".*(血压|血糖|心率|健康|头晕|身体).*")) {
            healthRecordRepository.findByUserId(userId).stream().limit(2).forEach(record ->
                    cards.add(new ScoredCard(
                            "health",
                            record.id(),
                            "健康记录",
                            "用户最近的%s记录是%s。".formatted(
                                    dataTypeLabel(record.dataType()),
                                    record.dataValue()),
                            0.88)));
        }

        if (text.matches(".*(公园|热闹|活动|节日|外面).*")) {
            cards.add(new ScoredCard(
                    "knowledge_hint",
                    0L,
                    "场景观察",
                    "可参考知识：外面很热闹时，常见原因可能是节日、社区活动、晨练、广场舞或周末集市。",
                    0.84));
        }

        if (text.matches(".*(北极|极光|冰雪).*")) {
            cards.add(new ScoredCard(
                    "knowledge_hint",
                    0L,
                    "想象话题",
                    "可参考知识：如果老人说想住北极，可以顺着聊极光、冰雪和寒冷生活，再温和回应实际不便。",
                    0.82));
        }

        if (text.matches(".*(老伴|去世|难过|心情不好|孤单|想他).*")) {
            cards.add(new ScoredCard(
                    "knowledge_hint",
                    0L,
                    "情绪安抚",
                    "可参考知识：老人表达失落或思念时，先共情，再鼓励他继续说感受，避免直接反驳。",
                    0.86));
        }
        return cards;
    }

    private void ensureDefaultKnowledge() {
        if (knowledgeChunkRepository.count() > 0) {
            return;
        }
        createKnowledgeChunk("头晕陪护建议", "health_faq", "如果老人持续头晕、胸闷或站立不稳，应先让老人坐下休息，必要时联系家属或医生。", "builtin://health/dizzy", "{\"topic\":\"头晕\"}");
        createKnowledgeChunk("情绪安抚建议", "care_faq", "当老人表达失落、孤独或想念家人时，先共情，再鼓励他继续说感受，避免直接反驳。", "builtin://care/emotion", "{\"topic\":\"情绪\"}");
        createKnowledgeChunk("公园热闹场景解释", "life_faq", "如果老人提到外面很热闹，可以从节日、社区活动、晨练、广场舞或周末集市这些角度自然回应。", "builtin://life/park", "{\"topic\":\"场景观察\"}");
        createKnowledgeChunk("北极居住常识", "knowledge_faq", "如果老人说想住北极，可以顺着想象聊气候、极光、冰雪和生活不便，再温和回应。", "builtin://knowledge/arctic", "{\"topic\":\"想象话题\"}");
    }

    private void startVectorWarmup() {
        Thread existing = warmupThread;
        if (existing != null && existing.isAlive()) {
            return;
        }
        warmupThread = new Thread(this::runVectorWarmupLoop, "rag-index-warmup");
        warmupThread.setDaemon(true);
        warmupThread.start();
    }

    private void runVectorWarmupLoop() {
        for (int attempt = 1; attempt <= 30 && !warmupStopRequested.get(); attempt++) {
            VectorReuseAssessment assessment = assessVectorReuse();
            if (!assessment.requiresFullRebuild()) {
                log.info("RAG vector warmup not needed. {}", assessment.summary());
                return;
            }
            try {
                modelServiceClient.health();
                RebuildStats stats = rebuildAllIndexes(true);
                VectorReuseAssessment after = assessVectorReuse();
                if (!after.requiresFullRebuild()) {
                    log.info(
                            "RAG vector warmup ready on attempt {}: {}",
                            attempt,
                            after.summary());
                    return;
                }
                log.info(
                        "RAG vector warmup pending on attempt {}: rebuilt memory {}/{}, knowledge {}/{}; {}",
                        attempt,
                        stats.memoryBuilt(),
                        stats.memoryExpected(),
                        stats.knowledgeBuilt(),
                        stats.knowledgeExpected(),
                        after.summary());
            } catch (Exception e) {
                log.info("RAG vector warmup waiting for model service on attempt {}: {}", attempt, e.getMessage());
            }
            sleepWarmup();
        }
        log.warn("RAG vector warmup did not finish during startup window; runtime lazy rebuild will remain enabled.");
    }

    private VectorReuseAssessment assessVectorReuse() {
        IndexReuseState memory = assessIndexReuse("memory", ragVectorIndexService.memoryState());
        IndexReuseState knowledge = assessIndexReuse("knowledge", ragVectorIndexService.knowledgeState());
        return new VectorReuseAssessment(memory, knowledge);
    }

    private IndexReuseState assessIndexReuse(String indexType, RagVectorIndexService.IndexState indexState) {
        int readyCount = vectorMetaRepository.countReady(indexType, EMBEDDING_MODEL_ID);
        int dirtyCount = vectorMetaRepository.countDirty(indexType, EMBEDDING_MODEL_ID);

        if (indexState.loadFailed()) {
            return new IndexReuseState(indexType, readyCount, dirtyCount, indexState, true, "bin load failed");
        }
        if (!indexState.fileExists()) {
            boolean needsRebuild = readyCount > 0;
            String reason = needsRebuild ? "bin missing while ready vectors exist" : "bin missing but no ready vectors";
            return new IndexReuseState(indexType, readyCount, dirtyCount, indexState, needsRebuild, reason);
        }
        if (readyCount != indexState.size()) {
            return new IndexReuseState(
                    indexType,
                    readyCount,
                    dirtyCount,
                    indexState,
                    true,
                    "bin size %d != ready meta %d".formatted(indexState.size(), readyCount));
        }
        if (dirtyCount > 0) {
            return new IndexReuseState(
                    indexType,
                    readyCount,
                    dirtyCount,
                    indexState,
                    false,
                    "bin reusable; %d dirty vectors will be backfilled async".formatted(dirtyCount));
        }
        return new IndexReuseState(indexType, readyCount, dirtyCount, indexState, false, "bin reusable");
    }

    private void sleepWarmup() {
        try {
            Thread.sleep(2000);
        } catch (InterruptedException e) {
            Thread.currentThread().interrupt();
        }
    }

    private String normalizeScope(String scope) {
        String value = scope == null ? "" : scope.trim().toLowerCase(Locale.ROOT);
        return switch (value) {
            case "knowledge", "memory", "hybrid" -> value;
            default -> "memory";
        };
    }

    private boolean includesMemory(String scope) {
        return !"knowledge".equals(scope);
    }

    private boolean includesKnowledge(String scope) {
        return "knowledge".equals(scope) || "hybrid".equals(scope);
    }

    private double similarity(Float distance) {
        return distance == null ? 0.0 : 1.0d / (1.0d + Math.max(0.0d, distance));
    }

    private double recencyBoost(LocalDateTime createdAt) {
        if (createdAt == null) {
            return 0.8;
        }
        long hours = Math.max(0L, Duration.between(createdAt, LocalDateTime.now()).toHours());
        return Math.max(0.65, Math.exp(-hours / 72.0));
    }

    private String relationshipLabel(String raw) {
        if (raw == null) {
            return "家属";
        }
        return switch (raw.toLowerCase(Locale.ROOT)) {
            case "daughter" -> "女儿";
            case "son" -> "儿子";
            case "wife", "husband", "spouse" -> "爱人";
            case "community" -> "社区护理站";
            default -> raw;
        };
    }

    private String dataTypeLabel(String raw) {
        if (raw == null) {
            return "健康";
        }
        return switch (raw.toLowerCase(Locale.ROOT)) {
            case "blood_pressure" -> "血压";
            case "blood_sugar" -> "血糖";
            case "heart_rate" -> "心率";
            case "temperature" -> "体温";
            default -> raw;
        };
    }

    private String summarize(String text) {
        if (text == null) {
            return "";
        }
        String cleaned = text.replaceAll("\\s+", " ").trim();
        return cleaned.length() <= 80 ? cleaned : cleaned.substring(0, 80);
    }

    private String normalizeQuery(String text) {
        if (text == null) {
            return "";
        }
        return text.replaceAll("[\\s，,。！？!?；;：:、]+", "").trim().toLowerCase(Locale.ROOT);
    }

    private double lexicalScore(String query, String content) {
        String normalizedContent = normalizeQuery(content);
        if (query.isBlank() || normalizedContent.isBlank()) {
            return 0.0;
        }
        if (normalizedContent.contains(query)) {
            return Math.min(0.95, 0.55 + (double) query.length() / Math.max(12, normalizedContent.length()));
        }
        int overlap = 0;
        for (int i = 0; i < query.length(); i++) {
            String token = query.substring(i, i + 1);
            if (normalizedContent.contains(token)) {
                overlap++;
            }
        }
        return (double) overlap / Math.max(query.length(), 1);
    }

    private double round(double value) {
        return Math.round(value * 10000.0) / 10000.0;
    }

    private record RebuildStats(int memoryExpected, int memoryBuilt, int knowledgeExpected, int knowledgeBuilt) {
        private static RebuildStats emptyMemory(int readyCount) {
            return new RebuildStats(readyCount, readyCount, 0, 0);
        }

        private static RebuildStats emptyKnowledge(int readyCount) {
            return new RebuildStats(0, 0, readyCount, readyCount);
        }
    }

    private record IndexReuseState(
            String indexType,
            int readyCount,
            int dirtyCount,
            RagVectorIndexService.IndexState indexState,
            boolean needsFullRebuild,
            String reason) {
        private String summary() {
            return "%s[file=%s,size=%d,ready=%d,dirty=%d,loadFailed=%s]: %s".formatted(
                    indexType,
                    indexState.fileExists(),
                    indexState.size(),
                    readyCount,
                    dirtyCount,
                    indexState.loadFailed(),
                    reason);
        }
    }

    private record VectorReuseAssessment(IndexReuseState memory, IndexReuseState knowledge) {
        private boolean requiresFullRebuild() {
            return memory.needsFullRebuild() || knowledge.needsFullRebuild();
        }

        private int totalReadyCount() {
            return memory.readyCount() + knowledge.readyCount();
        }

        private String summary() {
            return "memory=%s; knowledge=%s".formatted(memory.summary(), knowledge.summary());
        }
    }

    private record ScoredCard(
            String sourceType,
            long sourceId,
            String title,
            String cardText,
            double score) {
    }
}
