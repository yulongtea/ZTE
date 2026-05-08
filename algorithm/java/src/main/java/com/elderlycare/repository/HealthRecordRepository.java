package com.elderlycare.repository;

import com.elderlycare.model.HealthRecord;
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
 * 健康记录仓储。
 *
 * <p>负责健康数据的查询、统计与新增。当前数据结构采用
 * {@code data_type + data_value} 的宽松形式，便于在项目早期快速兼容不同指标。
 */
@Repository
public class HealthRecordRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public HealthRecordRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询指定用户的健康记录。
     *
     * @param userId 用户主键
     * @return 健康记录列表，按记录时间倒序排列
     */
    public List<HealthRecord> findByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, data_type, data_value, recorded_at
                FROM health_data
                WHERE user_id = ?
                ORDER BY recorded_at DESC
                """,
                rowMapper(),
                userId);
    }

    /**
     * 查询全局最新的健康记录。
     *
     * @param limit 返回条数上限
     * @return 最新健康记录列表
     */
    public List<HealthRecord> findLatest(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, data_type, data_value, recorded_at
                FROM health_data
                ORDER BY recorded_at DESC
                LIMIT ?
                """,
                rowMapper(),
                limit);
    }

    /**
     * 新增一条健康记录。
     *
     * @param userId 用户主键
     * @param dataType 数据类型
     * @param dataValue 数据值
     * @return 插入后的健康记录对象
     */
    public HealthRecord create(long userId, String dataType, String dataValue) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    "INSERT INTO health_data(user_id, data_type, data_value) VALUES (?, ?, ?)",
                    new String[] {"id"});
            statement.setLong(1, userId);
            statement.setString(2, dataType);
            statement.setString(3, dataValue);
            return statement;
        }, keyHolder);

        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                "SELECT id, user_id, data_type, data_value, recorded_at FROM health_data WHERE id = ?",
                rowMapper(),
                id);
    }

    /**
     * 删除指定健康记录。
     *
     * @param id 记录主键
     * @return 受影响行数
     */
    public int deleteById(long id) {
        return jdbcTemplate.update("DELETE FROM health_data WHERE id = ?", id);
    }

    /**
     * 统计健康记录总数。
     *
     * @return 健康记录总数
     */
    public long count() {
        Long count = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM health_data", Long.class);
        return count == null ? 0L : count;
    }

    /**
     * 构造健康记录行映射器。
     *
     * @return 健康记录行映射器
     */
    private RowMapper<HealthRecord> rowMapper() {
        return (rs, rowNum) -> new HealthRecord(
                rs.getLong("id"),
                rs.getLong("user_id"),
                rs.getString("data_type"),
                rs.getString("data_value"),
                toLocalDateTime(rs, "recorded_at"));
    }

    /**
     * 把数据库时间字符串转换为 {@link LocalDateTime}。
     *
     * @param rs 结果集
     * @param column 列名
     * @return 转换后的时间
     * @throws SQLException 读取列值失败时抛出
     */
    private LocalDateTime toLocalDateTime(ResultSet rs, String column) throws SQLException {
        String value = rs.getString(column);
        return value == null ? null : LocalDateTime.parse(value.replace(" ", "T"));
    }
}
