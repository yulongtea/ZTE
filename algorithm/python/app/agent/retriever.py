from __future__ import annotations

from typing import List, Optional

import numpy as np

from app.agent.schemas import RetrievedContext
from app.agent.store import AgentStore
from app.agent.vector_index import HnswVectorIndex
from app.intent import BgeOnnxEmbedder


class HybridRetriever:
    """Four-way retrieval: vector, keyword, profile graph, and recent memory."""

    def __init__(
        self,
        *,
        store: Optional[AgentStore] = None,
        embedder: Optional[BgeOnnxEmbedder] = None,
        index_name: str = "private_memory_bge",
    ) -> None:
        self.store = store or AgentStore()
        self.embedder = embedder or BgeOnnxEmbedder()
        self.index_name = index_name
        self.vector_index = HnswVectorIndex(self.store.indexes_dir / f"{index_name}.index")

    def add_text(
        self,
        text: str,
        *,
        namespace: str = "private_memory",
        privacy_level: str = "private",
        metadata: Optional[dict] = None,
        document_id: Optional[int] = None,
    ) -> Optional[int]:
        if not str(text or "").strip():
            return None
        chunk_id = self.store.add_chunk(
            namespace=namespace,
            text=text,
            privacy_level=privacy_level,
            metadata=metadata,
            document_id=document_id,
        )
        if not self.embedder.available():
            return chunk_id
        try:
            vector = self.embedder.embed(text)
            label = int(chunk_id)
            if self.vector_index.add([label], np.asarray(vector, dtype=np.float32)):
                self.store.register_vector_item(
                    self.index_name,
                    chunk_id=chunk_id,
                    hnsw_label=label,
                    model_name="bge-small-zh-v1.5-onnx",
                    dim=int(vector.shape[0]),
                )
        except Exception:
            return chunk_id
        return chunk_id

    def retrieve(self, query: str, *, user_id: int = 1, session_id: Optional[int] = None, limit: int = 5) -> List[RetrievedContext]:
        candidates: List[RetrievedContext] = []
        candidates.extend(self._vector_retrieve(query, limit=8))
        candidates.extend(self._keyword_retrieve(query, limit=8))
        candidates.extend(self._profile_retrieve(query, user_id=user_id, limit=5))
        candidates.extend(self._recent_retrieve(user_id=user_id, session_id=session_id, limit=5))
        return self._merge(candidates)[:limit]

    def _vector_retrieve(self, query: str, limit: int) -> List[RetrievedContext]:
        if not str(query or "").strip() or not self.embedder.available():
            return []
        try:
            vector = self.embedder.embed(query)
            hits = self.vector_index.search(vector, top_k=limit)
        except Exception:
            return []
        chunks = self.store.chunks_for_labels(self.index_name, [label for label, _ in hits])
        results: List[RetrievedContext] = []
        for label, score in hits:
            row = chunks.get(label)
            if not row:
                continue
            results.append(
                RetrievedContext(
                    source="vector",
                    text=str(row.get("text") or ""),
                    score=float(score),
                    privacy_level=str(row.get("privacy_level") or "public"),
                    metadata={"chunk_id": row.get("id"), "namespace": row.get("namespace")},
                )
            )
        return results

    def _keyword_retrieve(self, query: str, limit: int) -> List[RetrievedContext]:
        rows = self.store.keyword_search(query, limit=limit)
        return [
            RetrievedContext(
                source="keyword",
                text=str(row.get("text") or ""),
                score=0.72,
                privacy_level=str(row.get("privacy_level") or "public"),
                metadata={"chunk_id": row.get("id"), "namespace": row.get("namespace")},
            )
            for row in rows
        ]

    def _profile_retrieve(self, query: str, user_id: int, limit: int) -> List[RetrievedContext]:
        rows = self.store.profile_search(query, user_id=user_id, limit=limit)
        results: List[RetrievedContext] = []
        for row in rows:
            alias = row.get("stable_alias") or row.get("canonical_name") or ""
            entity_type = row.get("type") or "entity"
            mention = row.get("mention") or ""
            text = f"{alias} 是用户画像中的 {entity_type}"
            if mention and mention != alias:
                text += f"，别名为 {mention}"
            results.append(
                RetrievedContext(
                    source="profile",
                    text=text,
                    score=0.86,
                    privacy_level=str(row.get("privacy_level") or "private"),
                    metadata={"entity_id": row.get("id"), "entity_type": entity_type},
                )
            )
        return results

    def _recent_retrieve(self, user_id: int, session_id: Optional[int], limit: int) -> List[RetrievedContext]:
        rows = self.store.recent_memories(user_id=user_id, session_id=session_id, limit=limit)
        return [
            RetrievedContext(
                source="recent",
                text=str(row.get("text") or ""),
                score=0.78,
                privacy_level=str(row.get("privacy_level") or "private"),
                metadata={"memory_id": row.get("id"), "memory_type": row.get("memory_type")},
            )
            for row in rows
        ]

    @staticmethod
    def _merge(items: List[RetrievedContext]) -> List[RetrievedContext]:
        source_weight = {"profile": 1.2, "recent": 1.15, "keyword": 1.1, "vector": 1.0}
        dedup = {}
        for item in items:
            text = item.text.strip()
            if not text:
                continue
            weighted = item.score * source_weight.get(item.source, 1.0)
            prev = dedup.get(text)
            if prev is None or weighted > prev.score:
                dedup[text] = RetrievedContext(
                    source=item.source,
                    text=text,
                    score=round(weighted, 4),
                    privacy_level=item.privacy_level,
                    metadata=item.metadata,
                )
        return sorted(dedup.values(), key=lambda item: item.score, reverse=True)
