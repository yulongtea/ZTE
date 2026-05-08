package com.elderlycare.repository;

import com.elderlycare.model.UserProfile;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.List;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

/**
 * 用户仓储。
 *
 * <p>选择 {@link JdbcTemplate} 的原因很直接：
 * 现阶段项目刚建立后端骨架，优先要“稳定、轻量、少魔法”，
 * 直接 SQL 更有利于快速和 SQLite 对齐。
 *
 * <p>用户仓储目前只暴露最小查询与创建能力，未来如需支持分页、模糊检索、
 * 用户状态筛选等，可以继续在这里演进，而不影响上层 service/controller 接口。
 */
@Repository
public class UserRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public UserRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 查询全部用户。
     *
     * @return 按主键倒序排列的用户列表
     */
    public List<UserProfile> findAll() {
        return jdbcTemplate.query(
                "SELECT id, username, role, created_at FROM user ORDER BY id DESC",
                userRowMapper());
    }

    /**
     * 按主键查询用户。
     *
     * @param userId 用户主键
     * @return 用户对象的可选包装
     */
    public Optional<UserProfile> findById(long userId) {
        List<UserProfile> result = jdbcTemplate.query(
                "SELECT id, username, role, created_at FROM user WHERE id = ?",
                userRowMapper(),
                userId);
        return result.stream().findFirst();
    }

    /**
     * 创建新用户并回查结果。
     *
     * @param username 用户名
     * @param role 用户角色
     * @return 插入后的用户对象
     */
    public UserProfile create(String username, String role) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    "INSERT INTO user(username, role) VALUES (?, ?)",
                    new String[] {"id"});
            statement.setString(1, username);
            statement.setString(2, role);
            return statement;
        }, keyHolder);
        long id = keyHolder.getKey().longValue();
        return findById(id).orElseThrow(() -> new IllegalStateException("创建用户后无法读取回写数据"));
    }

    public UserProfile createWithIdIfAbsent(long id, String username, String role) {
        jdbcTemplate.update(
                "INSERT OR IGNORE INTO user(id, username, role) VALUES (?, ?, ?)",
                id,
                username,
                role);
        return findById(id).orElseThrow(() -> new IllegalStateException("无法创建默认用户: " + id));
    }

    public int update(long userId, String username, String role) {
        return jdbcTemplate.update(
                "UPDATE user SET username = ?, role = ? WHERE id = ?",
                username,
                role,
                userId);
    }

    /**
     * 删除用户。
     *
     * @param userId 用户主键
     * @return 受影响行数
     */
    public int deleteById(long userId) {
        return jdbcTemplate.update("DELETE FROM user WHERE id = ?", userId);
    }

    /**
     * 统计用户总数。
     *
     * @return 用户总数
     */
    public long count() {
        Long count = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM user", Long.class);
        return count == null ? 0L : count;
    }

    /**
     * 构造用户行映射器。
     *
     * @return 用户行映射器
     */
    private RowMapper<UserProfile> userRowMapper() {
        return (rs, rowNum) -> new UserProfile(
                rs.getLong("id"),
                rs.getString("username"),
                rs.getString("role"),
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
