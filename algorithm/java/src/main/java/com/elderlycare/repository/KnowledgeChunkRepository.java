package com.elderlycare.repository;

import com.elderlycare.model.KnowledgeChunk;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.Collections;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

@Repository
public class KnowledgeChunkRepository {
    private final JdbcTemplate jdbcTemplate;

    public KnowledgeChunkRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public KnowledgeChunk create(
            String title,
            String category,
            String content,
            String sourceUri,
            String tagsJson,
            String embeddingModelId,
            String summaryText) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO knowledge_chunk(
                        title, category, content, source_uri, tags_json,
                        embedding_model_id, embedding_status, summary_text
                    ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    new String[] {"id"});
            statement.setString(1, title);
            statement.setString(2, category);
            statement.setString(3, content);
            statement.setString(4, sourceUri);
            statement.setString(5, tagsJson);
            statement.setString(6, embeddingModelId);
            statement.setString(7, summaryText);
            return statement;
        }, keyHolder);
        return findById(keyHolder.getKey().longValue());
    }

    public long count() {
        Long count = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM knowledge_chunk", Long.class);
        return count == null ? 0L : count;
    }

    public List<KnowledgeChunk> findAll() {
        return jdbcTemplate.query(
                """
                SELECT id, title, category, content, source_uri, tags_json,
                       embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM knowledge_chunk
                ORDER BY updated_at DESC, id DESC
                """,
                rowMapper());
    }

    public KnowledgeChunk findById(long id) {
        List<KnowledgeChunk> results = jdbcTemplate.query(
                """
                SELECT id, title, category, content, source_uri, tags_json,
                       embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM knowledge_chunk
                WHERE id = ?
                """,
                rowMapper(),
                id);
        return results.isEmpty() ? null : results.get(0);
    }

    public List<KnowledgeChunk> findByIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return Collections.emptyList();
        }
        String placeholders = ids.stream().map(id -> "?").collect(Collectors.joining(","));
        List<KnowledgeChunk> chunks = jdbcTemplate.query(
                """
                SELECT id, title, category, content, source_uri, tags_json,
                       embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM knowledge_chunk
                WHERE id IN (%s)
                """.formatted(placeholders),
                rowMapper(),
                ids.toArray());
        Map<Long, KnowledgeChunk> byId = chunks.stream().collect(Collectors.toMap(KnowledgeChunk::id, chunk -> chunk));
        return ids.stream().map(byId::get).filter(java.util.Objects::nonNull).toList();
    }

    public List<KnowledgeChunk> findPending(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, title, category, content, source_uri, tags_json,
                       embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM knowledge_chunk
                WHERE embedding_status = 'pending'
                ORDER BY updated_at ASC, id ASC
                LIMIT ?
                """,
                rowMapper(),
                limit);
    }

    public void updateEmbeddingStatus(long id, String status) {
        jdbcTemplate.update(
                """
                UPDATE knowledge_chunk
                SET embedding_status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                status,
                id);
    }

    private RowMapper<KnowledgeChunk> rowMapper() {
        return (rs, rowNum) -> new KnowledgeChunk(
                rs.getLong("id"),
                rs.getString("title"),
                rs.getString("category"),
                rs.getString("content"),
                rs.getString("source_uri"),
                rs.getString("tags_json"),
                rs.getString("embedding_model_id"),
                rs.getString("embedding_status"),
                rs.getString("summary_text"),
                toLocalDateTime(rs, "created_at"),
                toLocalDateTime(rs, "updated_at"));
    }

    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }
}
