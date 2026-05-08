package com.elderlycare.repository;

import com.elderlycare.model.MedicationReminder;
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
 * 用药提醒仓储。
 *
 * <p>负责提醒数据的最小读写能力。当前提醒时间和频率先以字符串保存，
 * 目的是快速支撑演示与基础 CRUD，后续再视需求升级为更结构化的调度模型。
 */
@Repository
public class MedicationReminderRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public MedicationReminderRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询指定用户的用药提醒。
     *
     * @param userId 用户主键
     * @return 提醒列表，按创建时间倒序排列
     */
    public List<MedicationReminder> findByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, medication_name, dosage, reminder_time, frequency,
                       COALESCE(drug_category, '') AS drug_category, created_at
                FROM medication_reminder
                WHERE user_id = ?
                ORDER BY created_at DESC
                """,
                rowMapper(),
                userId);
    }

    /**
     * 查询全局最新提醒。
     *
     * @param limit 返回条数上限
     * @return 最新提醒列表
     */
    public List<MedicationReminder> findLatest(int limit) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, medication_name, dosage, reminder_time, frequency,
                       COALESCE(drug_category, '') AS drug_category, created_at
                FROM medication_reminder
                ORDER BY created_at DESC
                LIMIT ?
                """,
                rowMapper(),
                limit);
    }

    /**
     * 新增用药提醒。
     *
     * @param userId 用户主键
     * @param medicationName 药品名称
     * @param dosage 剂量
     * @param reminderTime 提醒时间
     * @param frequency 提醒频率
     * @return 插入后的提醒对象
     */
    public MedicationReminder create(long userId, String medicationName, String dosage, String reminderTime, String frequency, String drugCategory) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO medication_reminder(user_id, medication_name, dosage, reminder_time, frequency, drug_category)
                    VALUES (?, ?, ?, ?, ?, ?)
                    """,
                    new String[] {"id"});
            statement.setLong(1, userId);
            statement.setString(2, medicationName);
            statement.setString(3, dosage);
            statement.setString(4, reminderTime);
            statement.setString(5, frequency);
            statement.setString(6, drugCategory != null ? drugCategory : "");
            return statement;
        }, keyHolder);

        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                """
                SELECT id, user_id, medication_name, dosage, reminder_time, frequency,
                       COALESCE(drug_category, '') AS drug_category, created_at
                FROM medication_reminder
                WHERE id = ?
                """,
                rowMapper(),
                id);
    }

    /**
     * 删除指定用药提醒。
     *
     * @param id 提醒主键
     * @return 受影响行数
     */
    public int deleteById(long id) {
        return jdbcTemplate.update("DELETE FROM medication_reminder WHERE id = ?", id);
    }

    /**
     * 统计提醒总数。
     *
     * @return 提醒总数
     */
    public long count() {
        Long count = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM medication_reminder", Long.class);
        return count == null ? 0L : count;
    }

    /**
     * 构造提醒行映射器。
     *
     * @return 提醒行映射器
     */
    private RowMapper<MedicationReminder> rowMapper() {
        return (rs, rowNum) -> new MedicationReminder(
                rs.getLong("id"),
                rs.getLong("user_id"),
                rs.getString("medication_name"),
                rs.getString("dosage"),
                rs.getString("reminder_time"),
                rs.getString("frequency"),
                rs.getString("drug_category"),
                toLocalDateTime(rs, "created_at"));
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
