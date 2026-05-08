package com.elderlycare.repository;

import com.elderlycare.model.MemoryFact;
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
public class MemoryFactRepository {
    private final JdbcTemplate jdbcTemplate;

    public MemoryFactRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public MemoryFact create(
            long userId,
            Long sessionId,
            String factType,
            String content,
            String sourceKind,
            Long sourceId,
            double importance,
            String tagsJson,
            String embeddingModelId,
            String summaryText) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO memory_fact(
                        user_id, session_id, fact_type, content, source_kind, source_id,
                        importance, tags_json, embedding_model_id, embedding_status, summary_text
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    new String[] {"id"});
            statement.setLong(1, userId);
            if (sessionId == null) {
                statement.setNull(2, java.sql.Types.BIGINT);
            } else {
                statement.setLong(2, sessionId);
            }
            statement.setString(3, factType);
            statement.setString(4, content);
            statement.setString(5, sourceKind);
            if (sourceId == null) {
                statement.setNull(6, java.sql.Types.BIGINT);
            } else {
                statement.setLong(6, sourceId);
            }
            statement.setDouble(7, importance);
            statement.setString(8, tagsJson);
            statement.setString(9, embeddingModelId);
            statement.setString(10, summaryText);
            return statement;
        }, keyHolder);
        return findById(keyHolder.getKey().longValue());
    }

    public void deleteByUserId(long userId) {
        jdbcTemplate.update("DELETE FROM memory_fact WHERE user_id = ?", userId);
    }

    public List<MemoryFact> findByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, session_id, fact_type, content, source_kind, source_id,
                       importance, tags_json, embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM memory_fact
                WHERE user_id = ?
                ORDER BY updated_at DESC, id DESC
                """,
                rowMapper(),
                userId);
    }

    public List<MemoryFact> findAll() {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, session_id, fact_type, content, source_kind, source_id,
                       importance, tags_json, embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM memory_fact
                ORDER BY updated_at DESC, id DESC
                """,
                rowMapper());
    }

    public MemoryFact findById(long id) {
        List<MemoryFact> results = jdbcTemplate.query(
                """
                SELECT id, user_id, session_id, fact_type, content, source_kind, source_id,
                       importance, tags_json, embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM memory_fact
                WHERE id = ?
                """,
                rowMapper(),
                id);
        return results.isEmpty() ? null : results.get(0);
    }

    public List<MemoryFact> findByIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return Collections.emptyList();
        }
        String placeholders = ids.stream().map(id -> "?").collect(Collectors.joining(","));
        List<MemoryFact> facts = jdbcTemplate.query(
                """
                SELECT id, user_id, session_id, fact_type, content, source_kind, source_id,
                       importance, tags_json, embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM memory_fact
                WHERE id IN (%s)
                """.formatted(placeholders),
                rowMapper(),
                ids.toArray());
        Map<Long, MemoryFact> byId = facts.stream().collect(Collectors.toMap(MemoryFact::id, fact -> fact));
        return ids.stream().map(byId::get).filter(java.util.Objects::nonNull).toList();
    }

    public List<MemoryFact> findPending(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, session_id, fact_type, content, source_kind, source_id,
                       importance, tags_json, embedding_model_id, embedding_status, summary_text,
                       created_at, updated_at
                FROM memory_fact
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
                UPDATE memory_fact
                SET embedding_status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                status,
                id);
    }

    private RowMapper<MemoryFact> rowMapper() {
        return (rs, rowNum) -> new MemoryFact(
                rs.getLong("id"),
                rs.getLong("user_id"),
                readNullableLong(rs, "session_id"),
                rs.getString("fact_type"),
                rs.getString("content"),
                rs.getString("source_kind"),
                readNullableLong(rs, "source_id"),
                rs.getDouble("importance"),
                rs.getString("tags_json"),
                rs.getString("embedding_model_id"),
                rs.getString("embedding_status"),
                rs.getString("summary_text"),
                toLocalDateTime(rs, "created_at"),
                toLocalDateTime(rs, "updated_at"));
    }

    private Long readNullableLong(ResultSet rs, String column) throws SQLException {
        long value = rs.getLong(column);
        return rs.wasNull() ? null : value;
    }

    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }
}
