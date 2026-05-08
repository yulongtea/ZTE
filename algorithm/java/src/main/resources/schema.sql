-- 兴享智家老人看护智能体 - SQLite数据库初始化脚本
-- 数据库: elderly_care.db

CREATE TABLE IF NOT EXISTS user (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL CHECK(role IN ('elderly', 'family', 'admin')),
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS conversation_session (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    started_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    ended_at TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS conversation_message (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id INTEGER NOT NULL,
    role TEXT NOT NULL CHECK(role IN ('system', 'user', 'assistant', 'tool', 'event')),
    content TEXT NOT NULL,
    message_type TEXT NOT NULL DEFAULT 'chat',
    tool_name TEXT,
    metadata_json TEXT,
    embedding_model_id TEXT,
    embedding_status TEXT NOT NULL DEFAULT 'pending' CHECK(embedding_status IN ('pending', 'ready', 'failed', 'skipped')),
    summary_text TEXT,
    embedding_updated_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (session_id) REFERENCES conversation_session(id)
);

CREATE TABLE IF NOT EXISTS memory_fact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    session_id INTEGER,
    fact_type TEXT NOT NULL,
    content TEXT NOT NULL,
    source_kind TEXT,
    source_id INTEGER,
    importance REAL DEFAULT 0.5,
    tags_json TEXT,
    embedding_model_id TEXT,
    embedding_status TEXT NOT NULL DEFAULT 'pending' CHECK(embedding_status IN ('pending', 'ready', 'failed', 'skipped')),
    summary_text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (session_id) REFERENCES conversation_session(id)
);

CREATE TABLE IF NOT EXISTS knowledge_chunk (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    content TEXT NOT NULL,
    source_uri TEXT,
    tags_json TEXT,
    embedding_model_id TEXT,
    embedding_status TEXT NOT NULL DEFAULT 'pending' CHECK(embedding_status IN ('pending', 'ready', 'failed', 'skipped')),
    summary_text TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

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
);

CREATE TABLE IF NOT EXISTS medication_reminder (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    medication_name TEXT NOT NULL,
    dosage TEXT NOT NULL,
    reminder_time TEXT NOT NULL,
    frequency TEXT NOT NULL,
    drug_category TEXT DEFAULT '',
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS risk_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    event_type TEXT NOT NULL CHECK(event_type IN ('fall', 'inactivity', 'emergency', 'sitting_too_long', 'drink_reminder', 'abnormal_wakeup', 'night_get_up')),
    detected_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    confirmed BOOLEAN DEFAULT FALSE,
    resolved_at TIMESTAMP,
    confidence REAL,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS emergency_contact (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    contact_name TEXT NOT NULL,
    contact_phone TEXT NOT NULL,
    relationship TEXT NOT NULL,
    priority INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS health_data (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id INTEGER NOT NULL,
    data_type TEXT NOT NULL CHECK(data_type IN ('blood_pressure', 'heart_rate', 'blood_sugar', 'temperature')),
    data_value TEXT NOT NULL,
    source TEXT,
    extra_json TEXT,
    recorded_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id)
);

CREATE TABLE IF NOT EXISTS agent_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id TEXT NOT NULL UNIQUE,
    user_id INTEGER NOT NULL,
    session_id INTEGER,
    event_type TEXT NOT NULL,
    priority TEXT,
    action TEXT,
    event_payload_json TEXT,
    occurred_at TIMESTAMP,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (session_id) REFERENCES conversation_session(id)
);

CREATE TABLE IF NOT EXISTS tool_execution_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    request_id TEXT NOT NULL UNIQUE,
    session_id INTEGER,
    user_id INTEGER NOT NULL,
    trigger_type TEXT,
    trigger_event_id TEXT,
    tool_name TEXT NOT NULL,
    tool_args_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('pending', 'succeeded', 'failed')),
    result_json TEXT,
    side_effects_json TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES user(id),
    FOREIGN KEY (session_id) REFERENCES conversation_session(id)
);

CREATE TABLE IF NOT EXISTS information_broadcast (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    category TEXT NOT NULL,
    published_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    priority INTEGER DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_risk_event_user_time ON risk_event(user_id, detected_at);
CREATE INDEX IF NOT EXISTS idx_medication_reminder_user_time ON medication_reminder(user_id, reminder_time);
CREATE INDEX IF NOT EXISTS idx_conversation_message_session_time ON conversation_message(session_id, created_at);
CREATE INDEX IF NOT EXISTS idx_health_data_user_type_time ON health_data(user_id, data_type, recorded_at);
CREATE INDEX IF NOT EXISTS idx_conversation_session_user ON conversation_session(user_id);
CREATE INDEX IF NOT EXISTS idx_memory_fact_user_time ON memory_fact(user_id, updated_at);
CREATE INDEX IF NOT EXISTS idx_memory_fact_embedding_status ON memory_fact(embedding_status, updated_at);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunk_category_time ON knowledge_chunk(category, updated_at);
CREATE INDEX IF NOT EXISTS idx_knowledge_chunk_embedding_status ON knowledge_chunk(embedding_status, updated_at);
CREATE INDEX IF NOT EXISTS idx_vector_meta_status_index ON vector_meta(status, index_type, updated_at);
CREATE INDEX IF NOT EXISTS idx_vector_meta_source ON vector_meta(source_type, source_id, model_id);
CREATE INDEX IF NOT EXISTS idx_agent_event_user_time ON agent_event(user_id, occurred_at);
CREATE INDEX IF NOT EXISTS idx_tool_execution_user_time ON tool_execution_log(user_id, created_at);
CREATE INDEX IF NOT EXISTS idx_tool_execution_request ON tool_execution_log(request_id);
