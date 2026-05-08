package com.elderlycare.service;

import java.util.List;
import org.springframework.boot.CommandLineRunner;
import org.springframework.core.annotation.Order;
import org.springframework.jdbc.core.JdbcTemplate;
import org.springframework.stereotype.Component;

@Component
@Order(0)
public class SchemaMigrationService implements CommandLineRunner {
    private final JdbcTemplate jdbcTemplate;

    public SchemaMigrationService(JdbcTemplate jdbcTemplate) {
        this.jdbcTemplate = jdbcTemplate;
    }

    @Override
    public void run(String... args) {
        ensureUserAdminRoleAllowed();
        repairLegacyUserForeignKeys();
        ensureConversationMessageRagColumns();
        ensureVectorMetaTable();
        reconcileVectorMetaState();
    }

    private void ensureUserAdminRoleAllowed() {
        String sql = jdbcTemplate.queryForObject(
                "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'user'",
                String.class);
        if (sql == null || sql.contains("'admin'")) {
            return;
        }
        jdbcTemplate.execute("PRAGMA foreign_keys=off");
        jdbcTemplate.execute("ALTER TABLE user RENAME TO user_legacy_role");
        jdbcTemplate.execute(
                """
                CREATE TABLE user (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    role TEXT NOT NULL CHECK(role IN ('elderly', 'family', 'admin')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
                """);
        jdbcTemplate.execute("INSERT INTO user(id, username, role, created_at) SELECT id, username, role, created_at FROM user_legacy_role");
        jdbcTemplate.execute("DROP TABLE user_legacy_role");
        jdbcTemplate.execute("PRAGMA foreign_keys=on");
    }

    private void repairLegacyUserForeignKeys() {
        Integer count = jdbcTemplate.queryForObject(
                """
                SELECT COUNT(*)
                FROM sqlite_master
                WHERE type = 'table'
                  AND sql LIKE '%user_legacy_role%'
                """,
                Integer.class);
        if (count == null || count == 0) {
            return;
        }
        jdbcTemplate.execute("PRAGMA writable_schema=ON");
        jdbcTemplate.update(
                """
                UPDATE sqlite_master
                SET sql = replace(sql, 'REFERENCES "user_legacy_role"(id)', 'REFERENCES user(id)')
                WHERE type = 'table'
                  AND sql LIKE '%user_legacy_role%'
                """);
        jdbcTemplate.execute("PRAGMA writable_schema=OFF");
        Integer schemaVersion = jdbcTemplate.queryForObject("PRAGMA schema_version", Integer.class);
        int nextSchemaVersion = (schemaVersion == null ? 0 : schemaVersion) + 1;
        jdbcTemplate.execute("PRAGMA schema_version = " + nextSchemaVersion);
    }

    private void ensureConversationMessageRagColumns() {
        List<String> columns = jdbcTemplate.query(
                "PRAGMA table_info(conversation_message)",
                (rs, rowNum) -> rs.getString("name"));
        addColumnIfMissing(columns, "embedding_model_id", "ALTER TABLE conversation_message ADD COLUMN embedding_model_id TEXT");
        addColumnIfMissing(columns, "embedding_status", "ALTER TABLE conversation_message ADD COLUMN embedding_status TEXT NOT NULL DEFAULT 'pending'");
        addColumnIfMissing(columns, "summary_text", "ALTER TABLE conversation_message ADD COLUMN summary_text TEXT");
        addColumnIfMissing(columns, "embedding_updated_at", "ALTER TABLE conversation_message ADD COLUMN embedding_updated_at TIMESTAMP");
        jdbcTemplate.execute("CREATE INDEX IF NOT EXISTS idx_conversation_message_embedding_status ON conversation_message(embedding_status, created_at)");
    }

    private void ensureVectorMetaTable() {
        jdbcTemplate.execute(
                """
                CREATE TABLE IF NOT EXISTS vector_meta (
                    vector_label INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_type TEXT NOT NULL CHECK(source_type IN ('message', 'memory_fact', 'knowledge_chunk')),
                    source_id INTEGER NOT NULL,
                    index_type TEXT NOT NULL CHECK(index_type IN ('memory', 'knowledge')),
                    model_id TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending', 'ready', 'failed', 'tombstone')),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(source_type, source_id, model_id)
                )
                """);
        jdbcTemplate.execute("CREATE INDEX IF NOT EXISTS idx_vector_meta_status_index ON vector_meta(status, index_type, updated_at)");
        jdbcTemplate.execute("CREATE INDEX IF NOT EXISTS idx_vector_meta_source ON vector_meta(source_type, source_id, model_id)");
    }

    private void reconcileVectorMetaState() {
        jdbcTemplate.update(
                """
                UPDATE conversation_message
                SET embedding_status = 'pending'
                WHERE embedding_status = 'ready'
                  AND NOT EXISTS (
                      SELECT 1 FROM vector_meta
                      WHERE source_type = 'message'
                        AND source_id = conversation_message.id
                        AND model_id = 'bge_small_zh_v15'
                        AND status = 'ready'
                  )
                """);
        jdbcTemplate.update(
                """
                UPDATE memory_fact
                SET embedding_status = 'pending'
                WHERE embedding_status = 'ready'
                  AND NOT EXISTS (
                      SELECT 1 FROM vector_meta
                      WHERE source_type = 'memory_fact'
                        AND source_id = memory_fact.id
                        AND model_id = 'bge_small_zh_v15'
                        AND status = 'ready'
                  )
                """);
        jdbcTemplate.update(
                """
                UPDATE knowledge_chunk
                SET embedding_status = 'pending'
                WHERE embedding_status = 'ready'
                  AND NOT EXISTS (
                      SELECT 1 FROM vector_meta
                      WHERE source_type = 'knowledge_chunk'
                        AND source_id = knowledge_chunk.id
                        AND model_id = 'bge_small_zh_v15'
                        AND status = 'ready'
                  )
                """);
    }

    private void addColumnIfMissing(List<String> existingColumns, String columnName, String sql) {
        if (existingColumns.contains(columnName)) {
            return;
        }
        jdbcTemplate.execute(sql);
        existingColumns.add(columnName);
    }
}
