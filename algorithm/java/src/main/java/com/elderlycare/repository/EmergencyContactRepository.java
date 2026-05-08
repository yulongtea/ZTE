package com.elderlycare.repository;

import com.elderlycare.model.EmergencyContact;
import java.util.List;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

/**
 * 紧急联系人仓储。
 *
 * <p>该仓储负责联系人列表的查询与新增，数据规模较小，
 * 当前优先保证接口直观和排序稳定，不引入额外复杂抽象。
 */
@Repository
public class EmergencyContactRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public EmergencyContactRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询用户的紧急联系人列表。
     *
     * <p>按优先级升序排序，保证前端拿到数据后即可直接按通知顺序展示。
     *
     * @param userId 用户主键
     * @return 联系人列表
     */
    public List<EmergencyContact> findByUserId(long userId) {
        return jdbcTemplate.query(
                """
                SELECT id, user_id, contact_name, contact_phone, relationship, priority
                FROM emergency_contact
                WHERE user_id = ?
                ORDER BY priority ASC, id ASC
                """,
                rowMapper(),
                userId);
    }

    /**
     * 新增紧急联系人并回查完整对象。
     *
     * @param userId 用户主键
     * @param contactName 联系人姓名
     * @param contactPhone 联系电话
     * @param relationship 关系描述
     * @param priority 优先级
     * @return 插入后的联系人对象
     */
    public EmergencyContact create(long userId, String contactName, String contactPhone, String relationship, int priority) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO emergency_contact(user_id, contact_name, contact_phone, relationship, priority)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    new String[] {"id"});
            statement.setLong(1, userId);
            statement.setString(2, contactName);
            statement.setString(3, contactPhone);
            statement.setString(4, relationship);
            statement.setInt(5, priority);
            return statement;
        }, keyHolder);

        long id = keyHolder.getKey().longValue();
        return jdbcTemplate.queryForObject(
                """
                SELECT id, user_id, contact_name, contact_phone, relationship, priority
                FROM emergency_contact
                WHERE id = ?
                """,
                rowMapper(),
                id);
    }

    /**
     * 删除指定紧急联系人。
     *
     * @param id 联系人主键
     * @return 受影响行数
     */
    public int deleteById(long id) {
        return jdbcTemplate.update("DELETE FROM emergency_contact WHERE id = ?", id);
    }

    /**
     * 构造联系人行映射器。
     *
     * @return 联系人行映射器
     */
    private RowMapper<EmergencyContact> rowMapper() {
        return (rs, rowNum) -> new EmergencyContact(
                rs.getLong("id"),
                rs.getLong("user_id"),
                rs.getString("contact_name"),
                rs.getString("contact_phone"),
                rs.getString("relationship"),
                rs.getInt("priority"));
    }
}
