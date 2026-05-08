package com.elderlycare.repository;

import com.elderlycare.model.RiskEvent;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

/**
 * 风险事件仓储。
 *
 * <p>负责风险事件的查询、统计与新增。当前事件状态使用
 * {@code confirmed + resolved_at} 表示，足以支撑演示期的事件闭环。
 */
@Repository
public class RiskEventRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public RiskEventRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询指定用户的风险事件。
     *
     * @param userId 用户主键
     * @return 风险事件列表，按检测时间倒序排列
     */
    public List<RiskEvent> findByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, event_type, detected_at, confirmed, resolved_at, confidence
                FROM risk_event
                WHERE user_id = ?
                ORDER BY detected_at DESC
                """,
                rowMapper(),
                userId);
    }

    /**
     * 查询全局最新风险事件。
     *
     * @param limit 返回条数上限
     * @return 最新风险事件列表
     */
    public List<RiskEvent> findLatest(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, event_type, detected_at, confirmed, resolved_at, confidence
                FROM risk_event
                ORDER BY detected_at DESC
                LIMIT ?
                """,
                rowMapper(),
                limit);
    }

    /**
     * 新增风险事件。
     *
     * <p>置信度允许为空，便于兼容人工补录事件或尚未接入算法评分的场景。
     *
     * @param userId 用户主键
     * @param eventType 事件类型
     * @param confirmed 是否已确认
     * @param confidence 事件置信度，可为空
     * @return 插入后的风险事件对象
     */
    public RiskEvent create(long userId, String eventType, boolean confirmed, Double confidence) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO risk_event(user_id, event_type, confirmed, confidence)
                    VALUES (?, ?, ?, ?)
                    """,
                    new String[] {"id"});
            statement.setLong(1, userId);
            statement.setString(2, eventType);
            statement.setBoolean(3, confirmed);
            if (confidence == null) {
                statement.setNull(4, java.sql.Types.REAL);
            } else {
                statement.setDouble(4, confidence);
            }
            return statement;
        }, keyHolder);

        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                """
                SELECT id, user_id, event_type, detected_at, confirmed, resolved_at, confidence
                FROM risk_event
                WHERE id = ?
                """,
                rowMapper(),
                id);
    }

    /**
     * 统计风险事件总数。
     *
     * @return 风险事件总数
     */
    public long count() {
        Long count = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM risk_event", Long.class);
        return count == null ? 0L : count;
    }

    /**
     * 构造风险事件行映射器。
     *
     * @return 风险事件行映射器
     */
    private RowMapper<RiskEvent> rowMapper() {
        return (rs, rowNum) -> new RiskEvent(
                rs.getLong("id"),
                rs.getLong("user_id"),
                rs.getString("event_type"),
                toLocalDateTime(rs, "detected_at"),
                rs.getBoolean("confirmed"),
                toLocalDateTime(rs, "resolved_at"),
                (Double) rs.getObject("confidence"));
    }

    /**
     * 把数据库时间字符串转换为 {@link LocalDateTime}。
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
}
