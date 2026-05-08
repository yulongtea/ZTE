from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


PROJECT_ROOT = Path(__file__).resolve().parents[4]


def default_agent_dir() -> Path:
    data_dir = os.getenv("DATA_DIR", "").strip()
    root = Path(data_dir) if data_dir else PROJECT_ROOT / "var" / "lib" / "elderly-care"
    return root / "agent"


class AgentStore:
    """SQLite metadata store for edge-side agent memory, aliases, and RAG chunks."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self.agent_dir = default_agent_dir()
        self.agent_dir.mkdir(parents=True, exist_ok=True)
        self.db_path = Path(db_path) if db_path is not None else self.agent_dir / "agent.db"
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @property
    def indexes_dir(self) -> Path:
        path = self.agent_dir / "indexes"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS privacy_aliases (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    entity_type TEXT NOT NULL,
                    raw_value_hash TEXT NOT NULL,
                    raw_value TEXT NOT NULL,
                    stable_alias TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    UNIQUE(user_id, entity_type, raw_value_hash),
                    UNIQUE(user_id, stable_alias)
                );

                CREATE TABLE IF NOT EXISTS entities (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    type TEXT NOT NULL,
                    canonical_name TEXT NOT NULL,
                    stable_alias TEXT,
                    privacy_level TEXT NOT NULL DEFAULT 'private',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS entity_mentions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    entity_id INTEGER NOT NULL,
                    mention TEXT NOT NULL,
                    mention_hash TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT 'text',
                    confidence REAL NOT NULL DEFAULT 1.0,
                    created_at INTEGER NOT NULL,
                    UNIQUE(entity_id, mention_hash),
                    FOREIGN KEY(entity_id) REFERENCES entities(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS relations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    subject_id INTEGER NOT NULL,
                    predicate TEXT NOT NULL,
                    object_id INTEGER NOT NULL,
                    confidence REAL NOT NULL DEFAULT 1.0,
                    source TEXT NOT NULL DEFAULT 'rule',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(user_id, subject_id, predicate, object_id)
                );

                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    session_id INTEGER,
                    memory_type TEXT NOT NULL,
                    text TEXT NOT NULL,
                    mask_spans_json TEXT NOT NULL DEFAULT '[]',
                    privacy_level TEXT NOT NULL DEFAULT 'private',
                    importance REAL NOT NULL DEFAULT 0.5,
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    last_accessed_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS documents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    namespace TEXT NOT NULL,
                    title TEXT NOT NULL,
                    source TEXT NOT NULL DEFAULT '',
                    privacy_level TEXT NOT NULL DEFAULT 'public',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL
                );

                CREATE TABLE IF NOT EXISTS chunks (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    document_id INTEGER,
                    namespace TEXT NOT NULL,
                    text TEXT NOT NULL,
                    mask_spans_json TEXT NOT NULL DEFAULT '[]',
                    privacy_level TEXT NOT NULL DEFAULT 'public',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at INTEGER NOT NULL,
                    FOREIGN KEY(document_id) REFERENCES documents(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS vector_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    index_name TEXT NOT NULL,
                    chunk_id INTEGER NOT NULL,
                    hnsw_label INTEGER NOT NULL,
                    model_name TEXT NOT NULL,
                    dim INTEGER NOT NULL,
                    created_at INTEGER NOT NULL,
                    UNIQUE(index_name, chunk_id),
                    UNIQUE(index_name, hnsw_label),
                    FOREIGN KEY(chunk_id) REFERENCES chunks(id) ON DELETE CASCADE
                );
                """
            )

    def add_document(
        self,
        *,
        namespace: str,
        title: str,
        source: str = "",
        privacy_level: str = "public",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO documents
                (namespace, title, source, privacy_level, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    namespace,
                    title,
                    source,
                    privacy_level,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def hash_value(self, raw_value: str) -> str:
        salt = os.getenv("AGENT_ALIAS_SALT", "zte-edge-agent-local-salt")
        return hashlib.sha256(f"{salt}:{raw_value}".encode("utf-8")).hexdigest()

    def get_or_create_alias(self, user_id: int, entity_type: str, raw_value: str, prefix: str) -> str:
        raw = str(raw_value or "").strip()
        now = int(time.time())
        value_hash = self.hash_value(raw)
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT stable_alias FROM privacy_aliases
                WHERE user_id = ? AND entity_type = ? AND raw_value_hash = ?
                """,
                (user_id, entity_type, value_hash),
            ).fetchone()
            if row:
                conn.execute(
                    "UPDATE privacy_aliases SET last_seen_at = ? WHERE user_id = ? AND stable_alias = ?",
                    (now, user_id, row["stable_alias"]),
                )
                return str(row["stable_alias"])

            count = conn.execute(
                """
                SELECT COUNT(*) AS n FROM privacy_aliases
                WHERE user_id = ? AND stable_alias LIKE ?
                """,
                (user_id, f"{prefix}_%"),
            ).fetchone()["n"]
            alias = f"{prefix}_{int(count) + 1}"
            conn.execute(
                """
                INSERT INTO privacy_aliases
                (user_id, entity_type, raw_value_hash, raw_value, stable_alias, created_at, last_seen_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (user_id, entity_type, value_hash, raw, alias, now, now),
            )
            return alias

    def resolve_aliases(self, user_id: int, aliases: Iterable[str]) -> Dict[str, str]:
        alias_list = [str(item) for item in aliases if item]
        if not alias_list:
            return {}
        placeholders = ",".join("?" for _ in alias_list)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT stable_alias, raw_value FROM privacy_aliases
                WHERE user_id = ? AND stable_alias IN ({placeholders})
                """,
                (user_id, *alias_list),
            ).fetchall()
        return {str(row["stable_alias"]): str(row["raw_value"]) for row in rows}

    def add_memory(
        self,
        *,
        user_id: int,
        text: str,
        session_id: Optional[int] = None,
        memory_type: str = "dialogue",
        privacy_level: str = "private",
        importance: float = 0.5,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO memories
                (user_id, session_id, memory_type, text, privacy_level, importance, metadata_json, created_at, last_accessed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    session_id,
                    memory_type,
                    text,
                    privacy_level,
                    float(importance),
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def upsert_entity(
        self,
        *,
        user_id: int,
        entity_type: str,
        canonical_name: str,
        stable_alias: Optional[str] = None,
        privacy_level: str = "private",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            row = conn.execute(
                """
                SELECT id FROM entities
                WHERE user_id = ? AND type = ? AND canonical_name = ?
                """,
                (user_id, entity_type, canonical_name),
            ).fetchone()
            if row:
                entity_id = int(row["id"])
                conn.execute(
                    """
                    UPDATE entities
                    SET stable_alias = COALESCE(?, stable_alias),
                        privacy_level = ?,
                        metadata_json = ?,
                        updated_at = ?
                    WHERE id = ?
                    """,
                    (
                        stable_alias,
                        privacy_level,
                        json.dumps(metadata or {}, ensure_ascii=False),
                        now,
                        entity_id,
                    ),
                )
                return entity_id
            cur = conn.execute(
                """
                INSERT INTO entities
                (user_id, type, canonical_name, stable_alias, privacy_level, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    entity_type,
                    canonical_name,
                    stable_alias,
                    privacy_level,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            return int(cur.lastrowid)

    def add_entity_mention(
        self,
        *,
        entity_id: int,
        mention: str,
        source: str = "rule",
        confidence: float = 1.0,
    ) -> None:
        now = int(time.time())
        mention_hash = self.hash_value(mention)
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO entity_mentions
                (entity_id, mention, mention_hash, source, confidence, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (entity_id, mention, mention_hash, source, float(confidence), now),
            )

    def add_relation(
        self,
        *,
        user_id: int,
        subject_id: int,
        predicate: str,
        object_id: int,
        confidence: float = 1.0,
        source: str = "rule",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT INTO relations
                (user_id, subject_id, predicate, object_id, confidence, source, metadata_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(user_id, subject_id, predicate, object_id)
                DO UPDATE SET confidence = excluded.confidence,
                              metadata_json = excluded.metadata_json,
                              updated_at = excluded.updated_at
                """,
                (
                    user_id,
                    subject_id,
                    predicate,
                    object_id,
                    float(confidence),
                    source,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )

    def recent_memories(self, user_id: int, session_id: Optional[int] = None, limit: int = 5) -> List[Dict[str, Any]]:
        params: List[Any] = [user_id]
        session_clause = ""
        if session_id is not None:
            session_clause = "AND (session_id = ? OR session_id IS NULL)"
            params.append(session_id)
        params.append(limit)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM memories
                WHERE user_id = ? {session_clause}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def add_chunk(
        self,
        *,
        namespace: str,
        text: str,
        document_id: Optional[int] = None,
        privacy_level: str = "public",
        metadata: Optional[Dict[str, Any]] = None,
    ) -> int:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO chunks
                (document_id, namespace, text, privacy_level, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    document_id,
                    namespace,
                    text,
                    privacy_level,
                    json.dumps(metadata or {}, ensure_ascii=False),
                    now,
                ),
            )
            return int(cur.lastrowid)

    def register_vector_item(self, index_name: str, chunk_id: int, hnsw_label: int, model_name: str, dim: int) -> None:
        now = int(time.time())
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO vector_items
                (index_name, chunk_id, hnsw_label, model_name, dim, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (index_name, chunk_id, hnsw_label, model_name, dim, now),
            )

    def chunks_for_labels(self, index_name: str, labels: Iterable[int]) -> Dict[int, Dict[str, Any]]:
        label_list = [int(label) for label in labels]
        if not label_list:
            return {}
        placeholders = ",".join("?" for _ in label_list)
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT vi.hnsw_label, c.*
                FROM vector_items vi
                JOIN chunks c ON c.id = vi.chunk_id
                WHERE vi.index_name = ? AND vi.hnsw_label IN ({placeholders})
                """,
                (index_name, *label_list),
            ).fetchall()
        return {int(row["hnsw_label"]): dict(row) for row in rows}

    def keyword_search(self, query: str, limit: int = 8) -> List[Dict[str, Any]]:
        terms = [term for term in str(query or "").strip().split() if term]
        if not terms:
            compact = str(query or "").strip()
            terms = [compact] if compact else []
        if not terms:
            return []

        clauses = []
        params: List[Any] = []
        for term in terms[:4]:
            clauses.append("text LIKE ?")
            params.append(f"%{term}%")
        params.append(limit)

        with self._lock, self._connect() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM chunks
                WHERE {' OR '.join(clauses)}
                ORDER BY created_at DESC
                LIMIT ?
                """,
                params,
            ).fetchall()
        return [dict(row) for row in rows]

    def profile_search(self, query: str, user_id: int, limit: int = 5) -> List[Dict[str, Any]]:
        q = f"%{str(query or '').strip()}%"
        if q == "%%":
            return []
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                """
                SELECT e.*, m.mention
                FROM entities e
                LEFT JOIN entity_mentions m ON m.entity_id = e.id
                WHERE e.user_id = ? AND (e.canonical_name LIKE ? OR m.mention LIKE ? OR e.stable_alias LIKE ?)
                LIMIT ?
                """,
                (user_id, q, q, q, limit),
            ).fetchall()
        return [dict(row) for row in rows]
