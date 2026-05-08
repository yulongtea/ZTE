package com.elderlycare.agent.repository;

import com.elderlycare.agent.dto.AgentToolExecutionRequest;
import com.elderlycare.agent.dto.AgentTriggerContext;
import com.elderlycare.agent.model.AgentEvent;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.Instant;
import java.time.LocalDateTime;
import java.time.ZoneId;
import java.time.format.DateTimeFormatter;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

/**
 * 智能体事件仓储。
 *
 * <p>该仓储负责把与工具执行相关的事件事实快照落到数据库中。
 * 其核心目的不是驱动执行，而是保留可追溯的业务来源。
 */
@Repository
public class AgentEventRepository {
    /**
     * SQLite 日期时间格式化器。
     *
     * <p>当前项目统一把时间以 `yyyy-MM-dd HH:mm:ss` 形式写入 SQLite，
     * 与现有 repository 的读取逻辑保持一致。
     */
    private static final DateTimeFormatter SQLITE_TIME_FORMATTER =
            DateTimeFormatter.ofPattern("yyyy-MM-dd HH:mm:ss");

    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public AgentEventRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 如果请求中携带了事件 ID，则创建事件快照；若已存在则直接返回既有记录。
     *
     * @param request 工具执行请求
     * @param eventPayloadJson 事件载荷 JSON 字符串
     * @return 创建或命中的事件记录；若请求未携带事件 ID，则返回空
     */
    public Optional<AgentEvent> createIfAbsent(AgentToolExecutionRequest request, String eventPayloadJson) {
        AgentTriggerContext trigger = request.trigger();
        if (trigger == null || trigger.eventId() == null || trigger.eventId().isBlank()) {
            return Optional.empty();
        }

        Optional<AgentEvent> existing = findByEventId(trigger.eventId());
        if (existing.isPresent()) {
            return existing;
        }

        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO agent_event(
                        event_id, user_id, session_id, event_type, priority, action, event_payload_json, occurred_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    new String[] {"id"});
            statement.setString(1, trigger.eventId());
            statement.setLong(2, request.userId());
            if (request.sessionId() == null) {
                statement.setNull(3, java.sql.Types.BIGINT);
            } else {
                statement.setLong(3, request.sessionId());
            }
            statement.setString(4, trigger.type());
            statement.setString(5, trigger.priority());
            statement.setString(6, trigger.action());
            statement.setString(7, eventPayloadJson);
            if (trigger.timestamp() == null) {
                statement.setNull(8, java.sql.Types.VARCHAR);
            } else {
                statement.setString(8, formatTimestamp(trigger.timestamp()));
            }
            return statement;
        }, keyHolder);

        return Optional.of(findById(keyHolder.getKey().longValue()));
    }

    /**
     * 按事件 ID 查询事件快照。
     *
     * @param eventId 事件 ID
     * @return 查询结果
     */
    public Optional<AgentEvent> findByEventId(String eventId) {
        return jdbcTemplate.query(
                        """
                        SELECT id, event_id, user_id, session_id, event_type, priority, action,
                               event_payload_json, occurred_at, created_at
                        FROM agent_event
                        WHERE event_id = ?
                        """,
                        rowMapper(),
                        eventId)
                .stream()
                .findFirst();
    }

    /**
     * 按主键查询事件记录。
     *
     * @param id 事件主键
     * @return 事件对象
     */
    private AgentEvent findById(long id) {
        return jdbcTemplate.queryForObject(
                """
                SELECT id, event_id, user_id, session_id, event_type, priority, action,
                       event_payload_json, occurred_at, created_at
                FROM agent_event
                WHERE id = ?
                """,
                rowMapper(),
                id);
    }

    /**
     * 构造事件行映射器。
     *
     * @return 事件映射器
     */
    private RowMapper<AgentEvent> rowMapper() {
        return (rs, rowNum) -> new AgentEvent(
                rs.getLong("id"),
                rs.getString("event_id"),
                rs.getLong("user_id"),
                readNullableLong(rs, "session_id"),
                rs.getString("event_type"),
                rs.getString("priority"),
                rs.getString("action"),
                rs.getString("event_payload_json"),
                toLocalDateTime(rs, "occurred_at"),
                toLocalDateTime(rs, "created_at"));
    }

    /**
     * 将秒级 Unix 时间戳格式化为 SQLite 兼容文本。
     *
     * @param epochSeconds 秒级时间戳
     * @return SQLite 时间字符串
     */
    private String formatTimestamp(long epochSeconds) {
        return LocalDateTime.ofInstant(Instant.ofEpochSecond(epochSeconds), ZoneId.systemDefault())
                .format(SQLITE_TIME_FORMATTER);
    }

    /**
     * 把 SQLite 时间文本转换为 {@link LocalDateTime}。
     *
     * @param rs 结果集
     * @param column 列名
     * @return 转换后的时间
     * @throws SQLException 读取列失败时抛出
     */
    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }

    /**
     * 兼容 SQLite/JDBC 可能把整型列返回为 Integer 或 Long 的情况。
     *
     * @param rs 结果集
     * @param column 列名
     * @return long 值；若列为空则返回 null
     * @throws SQLException 读取列失败时抛出
     */
    private Long readNullableLong(ResultSet rs, String column) throws SQLException {
        Object value = rs.getObject(column);
        if (value == null) {
            return null;
        }
        if (value instanceof Number number) {
            return number.longValue();
        }
        return Long.valueOf(String.valueOf(value));
    }
}
