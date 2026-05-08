from __future__ import annotations

import sqlite3
from pathlib import Path
import sys

import numpy as np

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))

from app.agent.knowledge_base import KnowledgeBaseManager
from app.agent.retriever import HybridRetriever
from app.agent.store import AgentStore


class DummyEmbedder:
    def available(self) -> bool:
        return True

    def embed(self, text: str) -> np.ndarray:
        seed = float(len(text) or 1)
        return np.full((768,), seed, dtype=np.float32)


def test_knowledge_import_writes_sqlite_and_hnsw(tmp_path):
    store = AgentStore(db_path=tmp_path / "agent.db")
    retriever = HybridRetriever(store=store, embedder=DummyEmbedder(), index_name="test_kb")
    manager = KnowledgeBaseManager(store=store, retriever=retriever)

    result = manager.import_text(
        title="高血压护理",
        text="高血压老人建议每天固定时间测量血压。\n服药后注意头晕和低血压反应。",
        namespace="care_kb",
        privacy_level="public",
        chunk_size=18,
        chunk_overlap=4,
        metadata={"category": "health"},
    )

    assert result["document_id"] > 0
    assert result["chunk_count"] >= 2
    assert retriever.vector_index.count() == result["chunk_count"]
    assert retriever.vector_index.path.exists()

    with sqlite3.connect(store.db_path) as conn:
        doc_count = conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
        chunk_count = conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0]
        vector_count = conn.execute("SELECT COUNT(*) FROM vector_items").fetchone()[0]

    assert doc_count == 1
    assert chunk_count == result["chunk_count"]
    assert vector_count == result["chunk_count"]
