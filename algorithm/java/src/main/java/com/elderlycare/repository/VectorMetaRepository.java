package com.elderlycare.repository;

import com.elderlycare.model.VectorMeta;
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
public class VectorMetaRepository {
    private final JdbcTemplate jdbcTemplate;

    public VectorMetaRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    public VectorMeta ensurePending(String sourceType, long sourceId, String indexType, String modelId, int dim) {
        VectorMeta existing = findBySource(sourceType, sourceId, modelId);
        if (existing != null) {
            if ("tombstone".equals(existing.status()) || "failed".equals(existing.status())) {
                updateStatus(existing.vectorLabel(), "pending");
                return findByLabel(existing.vectorLabel());
            }
            return existing;
        }
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO vector_meta(source_type, source_id, index_type, model_id, dim, status)
                    VALUES (?, ?, ?, ?, ?, 'pending')
                    """,
                    new String[] {"vector_label"});
            statement.setString(1, sourceType);
            statement.setLong(2, sourceId);
            statement.setString(3, indexType);
            statement.setString(4, modelId);
            statement.setInt(5, dim);
            return statement;
        }, keyHolder);
        return findByLabel(keyHolder.getKey().intValue());
    }

    public VectorMeta findBySource(String sourceType, long sourceId, String modelId) {
        List<VectorMeta> rows = jdbcTemplate.query(
                """
                SELECT vector_label, source_type, source_id, index_type, model_id, dim, status, created_at, updated_at
                FROM vector_meta
                WHERE source_type = ? AND source_id = ? AND model_id = ?
                """,
                rowMapper(),
                sourceType,
                sourceId,
                modelId);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public VectorMeta findByLabel(int vectorLabel) {
        List<VectorMeta> rows = jdbcTemplate.query(
                """
                SELECT vector_label, source_type, source_id, index_type, model_id, dim, status, created_at, updated_at
                FROM vector_meta
                WHERE vector_label = ?
                """,
                rowMapper(),
                vectorLabel);
        return rows.isEmpty() ? null : rows.get(0);
    }

    public List<VectorMeta> findByLabels(List<Integer> labels) {
        if (labels == null || labels.isEmpty()) {
            return Collections.emptyList();
        }
        String placeholders = labels.stream().map(label -> "?").collect(Collectors.joining(","));
        List<VectorMeta> rows = jdbcTemplate.query(
                """
                SELECT vector_label, source_type, source_id, index_type, model_id, dim, status, created_at, updated_at
                FROM vector_meta
                WHERE vector_label IN (%s)
                """.formatted(placeholders),
                rowMapper(),
                labels.toArray());
        Map<Integer, VectorMeta> byLabel = rows.stream().collect(Collectors.toMap(VectorMeta::vectorLabel, row -> row));
        return labels.stream().map(byLabel::get).filter(java.util.Objects::nonNull).toList();
    }

    public List<VectorMeta> findReady(String indexType, String modelId) {
        return jdbcTemplate.query(
                """
                SELECT vector_label, source_type, source_id, index_type, model_id, dim, status, created_at, updated_at
                FROM vector_meta
                WHERE status = 'ready' AND index_type = ? AND model_id = ?
                ORDER BY vector_label ASC
                """,
                rowMapper(),
                indexType,
                modelId);
    }

    public int countReady(String indexType, String modelId) {
        Integer count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM vector_meta
                WHERE status = 'ready' AND index_type = ? AND model_id = ?
                """,
                Integer.class,
                indexType,
                modelId);
        return count == null ? 0 : count;
    }

    public int countDirty(String indexType, String modelId) {
        Integer count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM vector_meta
                WHERE status <> 'ready' AND index_type = ? AND model_id = ?
                """,
                Integer.class,
                indexType,
                modelId);
        return count == null ? 0 : count;
    }

    public void updateStatus(int vectorLabel, String status) {
        jdbcTemplate.update(
                """
                UPDATE vector_meta
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE vector_label = ?
                """,
                status,
                vectorLabel);
    }

    public void deleteBySourceIds(String sourceType, List<Long> sourceIds, String modelId) {
        if (sourceIds == null || sourceIds.isEmpty()) {
            return;
        }
        String placeholders = sourceIds.stream().map(id -> "?").collect(Collectors.joining(","));
        List<Object> args = new java.util.ArrayList<>();
        args.add(sourceType);
        args.addAll(sourceIds);
        args.add(modelId);
        jdbcTemplate.update(
                """
                DELETE FROM vector_meta
                WHERE source_type = ?
                  AND source_id IN (%s)
                  AND model_id = ?
                """.formatted(placeholders),
                args.toArray());
    }

    public void deleteBySourceIds(String sourceType, List<Long> sourceIds) {
        if (sourceIds == null || sourceIds.isEmpty()) {
            return;
        }
        String placeholders = sourceIds.stream().map(id -> "?").collect(Collectors.joining(","));
        List<Object> args = new java.util.ArrayList<>();
        args.add(sourceType);
        args.addAll(sourceIds);
        jdbcTemplate.update(
                """
                DELETE FROM vector_meta
                WHERE source_type = ? AND source_id IN (%s)
                """.formatted(placeholders),
                args.toArray());
    }

    private RowMapper<VectorMeta> rowMapper() {
        return (rs, rowNum) -> new VectorMeta(
                rs.getInt("vector_label"),
                rs.getString("source_type"),
                rs.getLong("source_id"),
                rs.getString("index_type"),
                rs.getString("model_id"),
                rs.getInt("dim"),
                rs.getString("status"),
                toLocalDateTime(rs, "created_at"),
                toLocalDateTime(rs, "updated_at"));
    }

    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }
}
