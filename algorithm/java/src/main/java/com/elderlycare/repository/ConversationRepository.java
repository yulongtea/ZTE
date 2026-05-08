package com.elderlycare.repository;

import com.elderlycare.model.ConversationMessage;
import com.elderlycare.model.ConversationSessionSummary;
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

/**
 * 对话数据仓储。
 *
 * <p>这里先提供基础会话和消息能力，
 * 让后续多轮对话、状态保持和任务续办有数据落点。
 *
 * <p>当前仓储使用原生 SQL 配合 {@link JdbcTemplate}，原因是：
 * - SQLite 场景下足够直接、稳定
 * - 便于精确控制查询字段和排序方式
 * - 对演示项目而言，比引入 ORM 更轻量
 */
@Repository
public class ConversationRepository {
    /**
     * 数据库访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public ConversationRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询某个用户下的全部会话摘要。
     *
     * <p>这里通过 {@code LEFT JOIN} 聚合消息数，是为了保证即使会话下还没有消息，
     * 也能正确返回会话本身。
     *
     * @param userId 用户主键
     * @return 会话摘要列表，按开始时间倒序排列
     */
    public List<ConversationSessionSummary> findSessionsByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT s.id,
                       s.user_id,
                       s.started_at,
                       s.ended_at,
                       COUNT(m.id) AS message_count
                FROM conversation_session s
                LEFT JOIN conversation_message m ON m.session_id = s.id
                WHERE s.user_id = ?
                GROUP BY s.id, s.user_id, s.started_at, s.ended_at
                ORDER BY s.started_at DESC
                """,
                sessionRowMapper(),
                userId);
    }

    /**
     * 创建会话并回查完整摘要。
     *
     * <p>插入完成后立即回查，而不是直接手工构造对象，目的是确保返回值完全以数据库真实写入结果为准，
     * 包括默认时间戳和聚合消息数。
     *
     * @param userId 用户主键
     * @return 新建会话摘要
     */
    public ConversationSessionSummary createSession(long userId) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    "INSERT INTO conversation_session(user_id) VALUES (?)",
                    new String[] {"id"});
            statement.setLong(1, userId);
            return statement;
        }, keyHolder);
        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                """
                SELECT s.id,
                       s.user_id,
                       s.started_at,
                       s.ended_at,
                       COUNT(m.id) AS message_count
                FROM conversation_session s
                LEFT JOIN conversation_message m ON m.session_id = s.id
                WHERE s.id = ?
                GROUP BY s.id, s.user_id, s.started_at, s.ended_at
                """,
                sessionRowMapper(),
                id);
    }

    /**
     * 查询某个会话下的全部消息。
     *
     * <p>排序使用 {@code created_at ASC, id ASC} 双重条件，
     * 避免同一时间戳下出现顺序不稳定的问题。
     *
     * @param sessionId 会话主键
     * @return 消息列表
     */
    public List<ConversationMessage> findMessagesBySessionId(long sessionId) {
        return jdbcTemplate.query(
                """
                SELECT id, session_id, role, content, created_at
                FROM conversation_message
                WHERE session_id = ?
                ORDER BY created_at ASC, id ASC
                """,
                messageRowMapper(),
                sessionId);
    }

    public List<ConversationMessage> findMessagesByIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return Collections.emptyList();
        }
        String placeholders = ids.stream().map(id -> "?").collect(Collectors.joining(","));
        List<ConversationMessage> messages = jdbcTemplate.query(
                """
                SELECT id, session_id, role, content, created_at
                FROM conversation_message
                WHERE id IN (%s)
                """.formatted(placeholders),
                messageRowMapper(),
                ids.toArray());
        Map<Long, ConversationMessage> byId = messages.stream().collect(Collectors.toMap(ConversationMessage::id, msg -> msg));
        return ids.stream().map(byId::get).filter(java.util.Objects::nonNull).toList();
    }

    public List<ConversationMessage> findAllMessages() {
        return jdbcTemplate.query(
                """
                SELECT id, session_id, role, content, created_at
                FROM conversation_message
                ORDER BY created_at ASC, id ASC
                """,
                messageRowMapper());
    }

    public List<Long> findSessionIdsByLeastRecentActivity() {
        return jdbcTemplate.query(
                """
                SELECT s.id
                FROM conversation_session s
                LEFT JOIN conversation_message m ON m.session_id = s.id
                GROUP BY s.id
                ORDER BY COALESCE(MAX(m.created_at), s.started_at) ASC, s.id ASC
                """,
                (rs, rowNum) -> rs.getLong("id"));
    }

    public ConversationMessage findMessageById(long id) {
        List<ConversationMessage> messages = jdbcTemplate.query(
                "SELECT id, session_id, role, content, created_at FROM conversation_message WHERE id = ?",
                messageRowMapper(),
                id);
        return messages.isEmpty() ? null : messages.get(0);
    }

    public List<ConversationMessage> findPendingMessages(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, session_id, role, content, created_at
                FROM conversation_message
                WHERE embedding_status = 'pending'
                ORDER BY created_at ASC, id ASC
                LIMIT ?
                """,
                messageRowMapper(),
                limit);
    }

    public List<ConversationMessage> findArchiveCandidates(int keepRecentMessages, int minAgeHours, int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, session_id, role, content, created_at
                FROM conversation_message
                WHERE id NOT IN (
                    SELECT id
                    FROM conversation_message
                    ORDER BY created_at DESC, id DESC
                    LIMIT ?
                )
                  AND created_at <= datetime('now', '-' || ? || ' hours')
                ORDER BY created_at ASC, id ASC
                LIMIT ?
                """,
                messageRowMapper(),
                Math.max(0, keepRecentMessages),
                Math.max(0, minAgeHours),
                Math.max(1, limit));
    }

    public void updateEmbeddingStatus(long id, String status) {
        jdbcTemplate.update(
                """
                UPDATE conversation_message
                SET embedding_status = ?, embedding_updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                status,
                id);
    }

    public void deleteMessagesByIds(List<Long> ids) {
        if (ids == null || ids.isEmpty()) {
            return;
        }
        String placeholders = ids.stream().map(id -> "?").collect(Collectors.joining(","));
        jdbcTemplate.update(
                "DELETE FROM conversation_message WHERE id IN (%s)".formatted(placeholders),
                ids.toArray());
    }

    public void deleteMessagesBySessionId(long sessionId) {
        jdbcTemplate.update("DELETE FROM conversation_message WHERE session_id = ?", sessionId);
    }

    public void deleteSessionById(long sessionId) {
        jdbcTemplate.update("DELETE FROM conversation_session WHERE id = ?", sessionId);
    }

    public long findUserIdBySessionId(long sessionId) {
        Long value = jdbcTemplate.queryForObject(
                "SELECT user_id FROM conversation_session WHERE id = ?",
                Long.class,
                sessionId);
        return value == null ? 0L : value;
    }

    /**
     * 为指定会话新增一条消息。
     *
     * @param sessionId 会话主键
     * @param role 消息角色
     * @param content 消息正文
     * @return 插入后的消息对象
     */
    public ConversationMessage createMessage(long sessionId, String role, String content) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO conversation_message(
                        session_id, role, content, embedding_model_id, embedding_status, summary_text
                    ) VALUES (?, ?, ?, ?, 'pending', ?)
                    """,
                    new String[] {"id"});
            statement.setLong(1, sessionId);
            statement.setString(2, role);
            statement.setString(3, content);
            statement.setString(4, "bge_small_zh_v15");
            statement.setString(5, summarize(content));
            return statement;
        }, keyHolder);

        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                "SELECT id, session_id, role, content, created_at FROM conversation_message WHERE id = ?",
                messageRowMapper(),
                id);
    }

    /**
     * 构造会话摘要行映射器。
     *
     * @return 会话摘要行映射器
     */
    private RowMapper<ConversationSessionSummary> sessionRowMapper() {
        return (rs, rowNum) -> new ConversationSessionSummary(
                rs.getLong("id"),
                rs.getLong("user_id"),
                toLocalDateTime(rs, "started_at"),
                toLocalDateTime(rs, "ended_at"),
                rs.getInt("message_count"));
    }

    /**
     * 构造消息行映射器。
     *
     * @return 消息行映射器
     */
    private RowMapper<ConversationMessage> messageRowMapper() {
        return (rs, rowNum) -> new ConversationMessage(
                rs.getLong("id"),
                rs.getLong("session_id"),
                rs.getString("role"),
                rs.getString("content"),
                toLocalDateTime(rs, "created_at"));
    }

    /**
     * 把 SQLite 返回的时间字符串转换为 {@link LocalDateTime}。
     *
     * <p>SQLite 常见时间格式是 {@code yyyy-MM-dd HH:mm:ss}，
     * 而 {@link LocalDateTime#parse(CharSequence)} 默认要求日期与时间之间是 {@code T}，
     * 因此这里统一做一次替换。
     *
     * @param rs 结果集
     * @param column 列名
     * @return 转换后的时间；若数据库值为空则返回 {@code null}
     * @throws SQLException 读取数据库列失败时抛出
     */
    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }

    private String summarize(String content) {
        if (content == null) {
            return "";
        }
        String trimmed = content.trim();
        return trimmed.length() <= 96 ? trimmed : trimmed.substring(0, 96);
    }
}
