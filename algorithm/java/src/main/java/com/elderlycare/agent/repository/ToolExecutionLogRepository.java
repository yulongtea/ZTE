package com.elderlycare.agent.repository;

import com.elderlycare.agent.model.ToolExecutionLog;
import java.sql.ResultSet;
import java.sql.SQLException;
import java.time.LocalDateTime;
import java.util.Optional;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.jdbc.core.RowMapper;
import org.springframework.jdbc.support.GeneratedKeyHolder;
import org.springframework.jdbc.support.KeyHolder;
import org.springframework.stereotype.Repository;

/**
 * 工具执行日志仓储。
 *
 * <p>该仓储只负责工具执行日志的数据读写，不承载业务编排判断。
 * 编排逻辑统一放在 service 层，仓储层保持“稳定、直接、易验证”的 SQL 访问风格。
 */
@Repository
public class ToolExecutionLogRepository {
    /**
     * JDBC 访问模板。
     */
    private final JdbcTemplate jdbcTemplate;

    /**
     * @param jdbcTemplate Spring JDBC 模板
     */
    public ToolExecutionLogRepository(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    /**
     * 按请求 ID 查询执行日志。
     *
     * <p>该方法主要用于幂等场景：如果同一个 `requestId` 已经执行过，就直接返回既有结果，
     * 避免再次触发数据库写入或外部通知。
     *
     * @param requestId 请求 ID
     * @return 命中的日志对象；若不存在则为空
     */
    public Optional<ToolExecutionLog> findByRequestId(String requestId) {
        return jdbcTemplate.query(
                        """
                        SELECT id, request_id, session_id, user_id, trigger_type, trigger_event_id,
                               tool_name, tool_args_json, status, result_json, side_effects_json,
                               error_code, error_message, created_at, updated_at
                        FROM tool_execution_log
                        WHERE request_id = ?
                        """,
                        rowMapper(),
                        requestId)
                .stream()
                .findFirst();
    }

    /**
     * 创建一条 `pending` 状态的执行日志。
     *
     * @param requestId 请求 ID
     * @param sessionId 会话 ID
     * @param userId 用户 ID
     * @param triggerType 触发类型
     * @param triggerEventId 触发事件 ID
     * @param toolName 工具名
     * @param toolArgsJson 工具参数 JSON
     * @return 新建日志
     */
    public ToolExecutionLog createPending(
            String requestId,
            Long sessionId,
            long userId,
            String triggerType,
            String triggerEventId,
            String toolName,
            String toolArgsJson) {
        KeyHolder keyHolder = new GeneratedKeyHolder();
        jdbcTemplate.update(connection -> {
            var statement = connection.prepareStatement(
                    """
                    INSERT INTO tool_execution_log(
                        request_id, session_id, user_id, trigger_type, trigger_event_id,
                        tool_name, tool_args_json, status
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending')
                    """,
                    new String[] {"id"});
            statement.setString(1, requestId);
            if (sessionId == null) {
                statement.setNull(2, java.sql.Types.BIGINT);
            } else {
                statement.setLong(2, sessionId);
            }
            statement.setLong(3, userId);
            statement.setString(4, triggerType);
            statement.setString(5, triggerEventId);
            statement.setString(6, toolName);
            statement.setString(7, toolArgsJson);
            return statement;
        }, keyHolder);
        return findById(keyHolder.getKey().longValue());
    }

    /**
     * 将执行日志更新为成功状态。
     *
     * @param id 日志主键
     * @param resultJson 结果 JSON
     * @param sideEffectsJson 副作用 JSON
     * @return 更新后的日志对象
     */
    public ToolExecutionLog markSucceeded(long id, String resultJson, String sideEffectsJson) {
        jdbcTemplate.update(
                """
                UPDATE tool_execution_log
                SET status = 'succeeded',
                    result_json = ?,
                    side_effects_json = ?,
                    error_code = NULL,
                    error_message = NULL,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                resultJson,
                sideEffectsJson,
                id);
        return findById(id);
    }

    /**
     * 将执行日志更新为失败状态。
     *
     * @param id 日志主键
     * @param errorCode 错误码
     * @param errorMessage 错误信息
     * @return 更新后的日志对象
     */
    public ToolExecutionLog markFailed(long id, String errorCode, String errorMessage) {
        jdbcTemplate.update(
                """
                UPDATE tool_execution_log
                SET status = 'failed',
                    error_code = ?,
                    error_message = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
                """,
                errorCode,
                errorMessage,
                id);
        return findById(id);
    }

    /**
     * 按主键查询一条执行日志。
     *
     * @param id 日志主键
     * @return 日志对象
     */
    private ToolExecutionLog findById(long id) {
        return jdbcTemplate.queryForObject(
                """
                SELECT id, request_id, session_id, user_id, trigger_type, trigger_event_id,
                       tool_name, tool_args_json, status, result_json, side_effects_json,
                       error_code, error_message, created_at, updated_at
                FROM tool_execution_log
                WHERE id = ?
                """,
                rowMapper(),
                id);
    }

    /**
     * 构造日志行映射器。
     *
     * @return 日志映射器
     */
    private RowMapper<ToolExecutionLog> rowMapper() {
        return (rs, rowNum) -> new ToolExecutionLog(
                rs.getLong("id"),
                rs.getString("request_id"),
                readNullableLong(rs, "session_id"),
                rs.getLong("user_id"),
                rs.getString("trigger_type"),
                rs.getString("trigger_event_id"),
                rs.getString("tool_name"),
                rs.getString("tool_args_json"),
                rs.getString("status"),
                rs.getString("result_json"),
                rs.getString("side_effects_json"),
                rs.getString("error_code"),
                rs.getString("error_message"),
                toLocalDateTime(rs, "created_at"),
                toLocalDateTime(rs, "updated_at"));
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
