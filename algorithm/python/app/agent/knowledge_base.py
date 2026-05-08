from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, List, Optional

from app.agent.retriever import HybridRetriever
from app.agent.store import AgentStore


class KnowledgeBaseManager:
    """Imports local documents, chunks them, and syncs SQLite + hnswlib."""

    def __init__(
        self,
        *,
        store: Optional[AgentStore] = None,
        retriever: Optional[HybridRetriever] = None,
    ) -> None:
        self.store = store or AgentStore()
        self.retriever = retriever or HybridRetriever(store=self.store)

    def import_text(
        self,
        *,
        title: str,
        text: str,
        namespace: str = "public_kb",
        privacy_level: str = "public",
        chunk_size: int = 360,
        chunk_overlap: int = 60,
        metadata: Optional[Dict[str, object]] = None,
        source: str = "inline_text",
    ) -> Dict[str, object]:
        clean_text = str(text or "").strip()
        if not clean_text:
            raise ValueError("knowledge text is empty")

        document_id = self.store.add_document(
            namespace=namespace,
            title=title,
            source=source,
            privacy_level=privacy_level,
            metadata=metadata,
        )
        chunks = self.chunk_text(clean_text, chunk_size=chunk_size, chunk_overlap=chunk_overlap)
        chunk_ids: List[int] = []
        for index, chunk_text in enumerate(chunks):
            chunk_id = self.retriever.add_text(
                chunk_text,
                namespace=namespace,
                privacy_level=privacy_level,
                metadata={
                    "document_id": document_id,
                    "chunk_index": index,
                    **(metadata or {}),
                },
                document_id=document_id,
            )
            if chunk_id is not None:
                chunk_ids.append(int(chunk_id))
        return {
            "document_id": document_id,
            "title": title,
            "namespace": namespace,
            "privacy_level": privacy_level,
            "chunk_count": len(chunk_ids),
            "chunk_ids": chunk_ids,
        }

    def import_file(
        self,
        *,
        path: str,
        title: Optional[str] = None,
        namespace: str = "public_kb",
        privacy_level: str = "public",
        chunk_size: int = 360,
        chunk_overlap: int = 60,
        metadata: Optional[Dict[str, object]] = None,
    ) -> Dict[str, object]:
        file_path = Path(path)
        if not file_path.exists():
            raise FileNotFoundError(f"knowledge file not found: {file_path}")
        if file_path.suffix.lower() not in {".txt", ".md", ".json", ".log"}:
            raise ValueError(f"unsupported knowledge file type: {file_path.suffix}")
        text = file_path.read_text(encoding="utf-8", errors="ignore")
        merged_metadata = {"file_path": str(file_path), **(metadata or {})}
        return self.import_text(
            title=title or file_path.stem,
            text=text,
            namespace=namespace,
            privacy_level=privacy_level,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
            metadata=merged_metadata,
            source=str(file_path),
        )

    @staticmethod
    def chunk_text(text: str, *, chunk_size: int = 360, chunk_overlap: int = 60) -> List[str]:
        normalized = str(text or "").replace("\r\n", "\n").strip()
        if not normalized:
            return []

        paragraphs = [part.strip() for part in normalized.split("\n") if part.strip()]
        chunks: List[str] = []
        buffer = ""
        for paragraph in paragraphs:
            candidate = f"{buffer}\n{paragraph}".strip() if buffer else paragraph
            if len(candidate) <= chunk_size:
                buffer = candidate
                continue
            if buffer:
                chunks.append(buffer)
            if len(paragraph) <= chunk_size:
                buffer = paragraph
                continue
            start = 0
            step = max(1, chunk_size - max(0, chunk_overlap))
            while start < len(paragraph):
                chunk = paragraph[start:start + chunk_size].strip()
                if chunk:
                    chunks.append(chunk)
                start += step
            buffer = ""

        if buffer:
            chunks.append(buffer)
        return chunks
