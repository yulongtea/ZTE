package com.elderlycare.controller;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.Set;
import java.util.regex.Pattern;
import org.springframework.http.HttpStatus;
import org.springframework.http.MediaType;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.web.bind.annotation.DeleteMapping;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.PathVariable;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.PutMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RequestParam;
import org.springframework.web.bind.annotation.ResponseStatus;
import org.springframework.web.bind.annotation.RestController;

/**
 * 运维数据库管理接口。
 *
 * <p>仅暴露项目业务表的受控 CRUD，不接受任意 SQL。前端可用它做全库查看、搜索和删除。
 */
@RestController
@RequestMapping(path = "/api/db", produces = MediaType.APPLICATION_JSON_VALUE)
public class DatabaseAdminController {
    private static final Pattern IDENTIFIER = Pattern.compile("[A-Za-z_][A-Za-z0-9_]*");
    private static final Set<String> HIDDEN_TABLES = Set.of("sqlite_sequence");

    private final JdbcTemplate jdbcTemplate;

    public DatabaseAdminController(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @GetMapping("/tables")
    public List<Map<String, Object>> listTables() {
        List<String> tables = businessTables();
        List<Map<String, Object>> result = new ArrayList<>();
        for (String table : tables) {
            Map<String, Object> item = new LinkedHashMap<>();
            item.put("name", table);
            item.put("primaryKey", primaryKey(table));
            item.put("columns", columns(table));
            item.put("count", count(table));
            result.add(item);
        }
        return result;
    }

    @GetMapping("/tables/{table}/rows")
    public Map<String, Object> listRows(
            @PathVariable String table,
            @RequestParam(defaultValue = "") String q,
            @RequestParam(defaultValue = "50") int limit,
            @RequestParam(defaultValue = "0") int offset) {
        requireTable(table);
        int safeLimit = Math.max(1, Math.min(limit, 200));
        int safeOffset = Math.max(0, offset);
        String pk = primaryKey(table);
        List<ColumnInfo> cols = columns(table);

        List<Object> params = new ArrayList<>();
        String where = buildSearchWhere(cols, q, params);
        String orderColumn = pk.isBlank() ? cols.get(0).name() : pk;
        String sql = "SELECT * FROM " + quote(table) + where + " ORDER BY " + quote(orderColumn) + " DESC LIMIT ? OFFSET ?";
        params.add(safeLimit);
        params.add(safeOffset);
        String countSql = "SELECT COUNT(*) FROM " + quote(table) + where;

        Map<String, Object> response = new LinkedHashMap<>();
        response.put("table", table);
        response.put("primaryKey", pk);
        response.put("columns", cols);
        response.put("total", jdbcTemplate.queryForObject(countSql, Long.class, params.subList(0, params.size() - 2).toArray()));
        response.put("limit", safeLimit);
        response.put("offset", safeOffset);
        response.put("rows", jdbcTemplate.queryForList(sql, params.toArray()));
        return response;
    }

    @PostMapping(path = "/tables/{table}/rows", consumes = MediaType.APPLICATION_JSON_VALUE)
    @ResponseStatus(HttpStatus.CREATED)
    public Map<String, Object> createRow(@PathVariable String table, @RequestBody Map<String, Object> body) {
        requireTable(table);
        List<ColumnInfo> cols = columns(table);
        String pk = primaryKey(table);
        List<String> allowed = cols.stream().map(ColumnInfo::name).filter(c -> !c.equals(pk)).toList();
        Map<String, Object> values = sanitizedValues(body, allowed);
        if (values.isEmpty()) {
            throw new IllegalArgumentException("没有可写入字段");
        }
        String names = String.join(", ", values.keySet().stream().map(DatabaseAdminController::quote).toList());
        String marks = String.join(", ", values.keySet().stream().map(k -> "?").toList());
        jdbcTemplate.update("INSERT INTO " + quote(table) + " (" + names + ") VALUES (" + marks + ")", values.values().toArray());
        Object id = jdbcTemplate.queryForObject("SELECT last_insert_rowid()", Object.class);
        return Map.of("table", table, "primaryKey", pk, "id", id, "created", true);
    }

    @PutMapping(path = "/tables/{table}/rows/{id}", consumes = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> updateRow(
            @PathVariable String table,
            @PathVariable String id,
            @RequestBody Map<String, Object> body) {
        requireTable(table);
        String pk = requirePrimaryKey(table);
        List<String> allowed = columns(table).stream().map(ColumnInfo::name).filter(c -> !c.equals(pk)).toList();
        Map<String, Object> values = sanitizedValues(body, allowed);
        if (values.isEmpty()) {
            throw new IllegalArgumentException("没有可更新字段");
        }
        List<Object> params = new ArrayList<>(values.values());
        params.add(id);
        String assignments = String.join(", ", values.keySet().stream().map(k -> quote(k) + " = ?").toList());
        int affected = jdbcTemplate.update(
                "UPDATE " + quote(table) + " SET " + assignments + " WHERE " + quote(pk) + " = ?",
                params.toArray());
        return Map.of("table", table, "primaryKey", pk, "id", id, "updated", affected);
    }

    @DeleteMapping("/tables/{table}/rows/{id}")
    public Map<String, Object> deleteRow(@PathVariable String table, @PathVariable String id) {
        requireTable(table);
        String pk = requirePrimaryKey(table);
        int affected = jdbcTemplate.update(
                "DELETE FROM " + quote(table) + " WHERE " + quote(pk) + " = ?",
                id);
        return Map.of("table", table, "primaryKey", pk, "id", id, "deleted", affected);
    }

    @PostMapping(path = "/tables/{table}/bulk-delete", consumes = MediaType.APPLICATION_JSON_VALUE)
    public Map<String, Object> bulkDelete(@PathVariable String table, @RequestBody Map<String, Object> body) {
        requireTable(table);
        String pk = requirePrimaryKey(table);
        Object rawIds = body.get("ids");
        if (!(rawIds instanceof List<?> ids) || ids.isEmpty()) {
            throw new IllegalArgumentException("ids 不能为空");
        }
        int deleted = 0;
        for (Object id : ids) {
            deleted += jdbcTemplate.update(
                    "DELETE FROM " + quote(table) + " WHERE " + quote(pk) + " = ?",
                    String.valueOf(id));
        }
        return Map.of("table", table, "primaryKey", pk, "deleted", deleted);
    }

    private List<String> businessTables() {
        return jdbcTemplate.queryForList(
                        "SELECT name FROM sqlite_master WHERE type = 'table' ORDER BY name",
                        String.class)
                .stream()
                .filter(name -> !name.startsWith("sqlite_"))
                .filter(name -> !HIDDEN_TABLES.contains(name))
                .filter(DatabaseAdminController::validIdentifier)
                .toList();
    }

    private void requireTable(String table) {
        if (!validIdentifier(table) || !businessTables().contains(table)) {
            throw new IllegalArgumentException("未知或不允许访问的数据表: " + table);
        }
    }

    private String requirePrimaryKey(String table) {
        String pk = primaryKey(table);
        if (pk.isBlank()) {
            throw new IllegalArgumentException("表没有可用于单行操作的主键: " + table);
        }
        return pk;
    }

    private String primaryKey(String table) {
        for (ColumnInfo col : columns(table)) {
            if (col.pk() > 0) {
                return col.name();
            }
        }
        return "";
    }

    private List<ColumnInfo> columns(String table) {
        requireIdentifier(table);
        return jdbcTemplate.query(
                "PRAGMA table_info(" + quote(table) + ")",
                (rs, rowNum) -> new ColumnInfo(
                        rs.getString("name"),
                        rs.getString("type"),
                        rs.getInt("notnull") == 1,
                        rs.getObject("dflt_value"),
                        rs.getInt("pk")));
    }

    private long count(String table) {
        Long value = jdbcTemplate.queryForObject("SELECT COUNT(*) FROM " + quote(table), Long.class);
        return value == null ? 0L : value;
    }

    private String buildSearchWhere(List<ColumnInfo> cols, String q, List<Object> params) {
        String needle = q == null ? "" : q.trim().toLowerCase(Locale.ROOT);
        if (needle.isBlank()) {
            return "";
        }
        List<String> parts = new ArrayList<>();
        for (ColumnInfo col : cols) {
            parts.add("LOWER(CAST(" + quote(col.name()) + " AS TEXT)) LIKE ?");
            params.add("%" + needle + "%");
        }
        return " WHERE " + String.join(" OR ", parts);
    }

    private Map<String, Object> sanitizedValues(Map<String, Object> body, List<String> allowed) {
        Map<String, Object> values = new LinkedHashMap<>();
        if (body == null) {
            return values;
        }
        for (String key : allowed) {
            if (body.containsKey(key)) {
                values.put(key, body.get(key));
            }
        }
        return values;
    }

    private static boolean validIdentifier(String value) {
        return value != null && IDENTIFIER.matcher(value).matches();
    }

    private static void requireIdentifier(String value) {
        if (!validIdentifier(value)) {
            throw new IllegalArgumentException("非法标识符: " + value);
        }
    }

    private static String quote(String identifier) {
        requireIdentifier(identifier);
        return "\"" + identifier + "\"";
    }

    public record ColumnInfo(String name, String type, boolean required, Object defaultValue, int pk) {
    }
}
