package com.elderlycare.service;

import com.elderlycare.model.ConversationMessage;
import com.elderlycare.model.MemoryFact;
import com.elderlycare.repository.ConversationRepository;
import com.elderlycare.repository.MemoryFactRepository;
import com.elderlycare.repository.VectorMetaRepository;
import java.time.LocalDateTime;
import java.util.ArrayList;
import java.util.List;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.boot.CommandLineRunner;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.core.annotation.Order;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

@Service
@Order(20)
public class ConversationCompactionService implements CommandLineRunner {
    private static final Logger log = LoggerFactory.getLogger(ConversationCompactionService.class);
    private static final String EMBEDDING_MODEL_ID = "bge_small_zh_v15";

    private final ConversationRepository conversationRepository;
    private final MemoryFactRepository memoryFactRepository;
    private final VectorMetaRepository vectorMetaRepository;
    private final RagAsyncIndexingService ragAsyncIndexingService;
    private final RagService ragService;
    private final JdbcTemplate jdbcTemplate;
    private final boolean enabled;
    private final int hotMessagesPerSession;
    private final int olderThanMinutes;
    private final int maxMessagesPerRun;
    private final int startupRounds;
    private final int vacuumThreshold;

    public ConversationCompactionService(
            ConversationRepository conversationRepository,
            MemoryFactRepository memoryFactRepository,
            VectorMetaRepository vectorMetaRepository,
            RagAsyncIndexingService ragAsyncIndexingService,
            RagService ragService,
            JdbcTemplate jdbcTemplate,
            @Value("${conversation-retention.enabled:true}") boolean enabled,
            @Value("${conversation-retention.hot-messages-per-session:60}") int hotMessagesPerSession,
            @Value("${conversation-retention.older-than-minutes:30}") int olderThanMinutes,
            @Value("${conversation-retention.max-messages-per-run:120}") int maxMessagesPerRun,
            @Value("${conversation-retention.startup-rounds:6}") int startupRounds,
            @Value("${conversation-retention.vacuum-threshold:80}") int vacuumThreshold) {
        this.conversationRepository = conversationRepository;
        this.memoryFactRepository = memoryFactRepository;
        this.vectorMetaRepository = vectorMetaRepository;
        this.ragAsyncIndexingService = ragAsyncIndexingService;
        this.ragService = ragService;
        this.jdbcTemplate = jdbcTemplate;
        this.enabled = enabled;
        this.hotMessagesPerSession = hotMessagesPerSession;
        this.olderThanMinutes = olderThanMinutes;
        this.maxMessagesPerRun = maxMessagesPerRun;
        this.startupRounds = startupRounds;
        this.vacuumThreshold = vacuumThreshold;
    }

    @Override
    public void run(String... args) {
        if (!enabled || startupRounds <= 0) {
            return;
        }
        int totalDeleted = 0;
        int totalArchivedSessions = 0;
        for (int round = 0; round < startupRounds; round++) {
            CompactionStats stats = compactColdMessages(maxMessagesPerRun);
            totalDeleted += stats.deletedMessages();
            totalArchivedSessions += stats.archivedSessions();
            if (stats.deletedMessages() <= 0) {
                break;
            }
        }
        if (totalDeleted > 0) {
            log.info(
                    "Startup conversation compaction archived {} session batches and removed {} stale messages.",
                    totalArchivedSessions,
                    totalDeleted);
        }
    }

    @Scheduled(
            fixedDelayString = "${conversation-retention.fixed-delay-ms:600000}",
            initialDelayString = "${conversation-retention.initial-delay-ms:120000}")
    public void compactIfNeeded() {
        if (!enabled) {
            return;
        }
        CompactionStats stats = compactColdMessages(maxMessagesPerRun);
        if (stats.deletedMessages() <= 0) {
            return;
        }
        log.info(
                "Conversation compaction archived {} session batches and removed {} stale messages.",
                stats.archivedSessions(),
                stats.deletedMessages());
    }

    private CompactionStats compactColdMessages(int budget) {
        LocalDateTime cutoff = LocalDateTime.now().minusMinutes(Math.max(1, olderThanMinutes));
        int deletedMessages = 0;
        int archivedSessions = 0;
        boolean rebuildNeeded = false;

        for (Long sessionId : conversationRepository.findSessionIdsByLeastRecentActivity()) {
            if (deletedMessages >= budget) {
                break;
            }
            List<ConversationMessage> allMessages = conversationRepository.findMessagesBySessionId(sessionId);
            if (allMessages.size() <= hotMessagesPerSession) {
                continue;
            }
            int removableCount = allMessages.size() - hotMessagesPerSession;
            List<ConversationMessage> candidates = new ArrayList<>();
            for (ConversationMessage message : allMessages.subList(0, removableCount)) {
                if (deletedMessages + candidates.size() >= budget) {
                    break;
                }
                if (message.createdAt() == null || !message.createdAt().isBefore(cutoff)) {
                    continue;
                }
                if (message.content() == null || message.content().isBlank()) {
                    continue;
                }
                if ("system".equals(message.role())) {
                    continue;
                }
                candidates.add(message);
            }
            if (candidates.isEmpty()) {
                continue;
            }

            long userId = conversationRepository.findUserIdBySessionId(sessionId);
            String summary = buildArchiveSummary(candidates);
            MemoryFact archive = memoryFactRepository.create(
                    userId,
                    sessionId,
                    "conversation_archive",
                    summary,
                    "conversation_compaction",
                    sessionId,
                    0.58,
                    "{\"kind\":\"lru_compaction\",\"sessionId\":%d,\"messageCount\":%d}".formatted(sessionId, candidates.size()),
                    EMBEDDING_MODEL_ID,
                    shorten(summary, 96));
            ragAsyncIndexingService.enqueueMemoryFact(archive.id());

            List<Long> messageIds = candidates.stream().map(ConversationMessage::id).toList();
            vectorMetaRepository.deleteBySourceIds("message", messageIds);
            conversationRepository.deleteMessagesByIds(messageIds);
            deletedMessages += messageIds.size();
            archivedSessions++;
            rebuildNeeded = true;
        }

        if (!rebuildNeeded) {
            int orphanVectorsDeleted = cleanupOrphanVectors();
            if (orphanVectorsDeleted <= 0) {
                return new CompactionStats(0, 0, 0);
            }
            ragService.rebuildAllIndexes();
            reclaimSpace(orphanVectorsDeleted);
            return new CompactionStats(0, 0, orphanVectorsDeleted);
        }

        int orphanVectorsDeleted = cleanupOrphanVectors();
        ragService.rebuildAllIndexes();
        reclaimSpace(deletedMessages + orphanVectorsDeleted);
        return new CompactionStats(archivedSessions, deletedMessages, orphanVectorsDeleted);
    }

    private int cleanupOrphanVectors() {
        int removed = 0;
        removed += jdbcTemplate.update(
                """
                DELETE FROM vector_meta
                WHERE source_type = 'message'
                  AND source_id NOT IN (SELECT id FROM conversation_message)
                """);
        removed += jdbcTemplate.update(
                """
                DELETE FROM vector_meta
                WHERE source_type = 'memory_fact'
                  AND source_id NOT IN (SELECT id FROM memory_fact)
                """);
        removed += jdbcTemplate.update(
                """
                DELETE FROM vector_meta
                WHERE source_type = 'knowledge_chunk'
                  AND source_id NOT IN (SELECT id FROM knowledge_chunk)
                """);
        if (removed > 0) {
            log.info("Conversation compaction removed {} orphan vector_meta rows.", removed);
        }
        return removed;
    }

    private String buildArchiveSummary(List<ConversationMessage> messages) {
        List<String> snippets = new ArrayList<>();
        for (ConversationMessage message : messages) {
            String roleLabel = switch (message.role()) {
                case "user" -> "用户";
                case "assistant" -> "助手";
                case "tool" -> "工具";
                case "event" -> "事件";
                default -> "对话";
            };
            String content = shorten(message.content(), 48);
            if (content.isBlank()) {
                continue;
            }
            snippets.add(roleLabel + "提到：" + content);
            if (snippets.size() >= 12) {
                break;
            }
        }
        if (snippets.isEmpty()) {
            return "历史测试对话已压缩归档。";
        }
        return "历史对话压缩摘要：" + String.join("；", snippets);
    }

    private void reclaimSpace(int deletedMessages) {
        try {
            jdbcTemplate.execute("PRAGMA wal_checkpoint(TRUNCATE)");
            if (deletedMessages >= vacuumThreshold) {
                jdbcTemplate.execute("VACUUM");
            } else {
                jdbcTemplate.execute("PRAGMA optimize");
            }
        } catch (Exception e) {
            log.warn("Conversation compaction cleanup failed: {}", e.getMessage());
        }
    }

    private String shorten(String text, int limit) {
        if (text == null) {
            return "";
        }
        String cleaned = text.replaceAll("\\s+", " ").trim();
        return cleaned.length() <= limit ? cleaned : cleaned.substring(0, limit);
    }

    private record CompactionStats(int archivedSessions, int deletedMessages, int deletedVectors) {
    }
}
