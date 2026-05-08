from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))

from app.agent import AgentStore
from app.agent.retriever import HybridRetriever


class NoopEmbedder:
    def available(self) -> bool:
        return False


def test_retriever_keyword_path_returns_local_chunk(tmp_path):
    store = AgentStore(db_path=tmp_path / "agent.db")
    retriever = HybridRetriever(store=store, embedder=NoopEmbedder())
    retriever.add_text("降压药建议按医嘱固定时间服用。", namespace="public_kb", privacy_level="public")

    results = retriever.retrieve("降压药", user_id=1, limit=3)

    assert results
    assert results[0].source == "keyword"
    assert "降压药" in results[0].text
