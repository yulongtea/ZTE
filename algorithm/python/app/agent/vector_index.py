from __future__ import annotations

from pathlib import Path
from typing import Iterable, List, Tuple

import numpy as np


class HnswVectorIndex:
    def __init__(
        self,
        path: str | Path,
        *,
        dim: int = 768,
        space: str = "cosine",
        max_elements: int = 10000,
        m: int = 16,
        ef_construction: int = 100,
        ef_search: int = 32,
    ) -> None:
        self.path = Path(path)
        self.dim = dim
        self.space = space
        self.max_elements = max_elements
        self.m = m
        self.ef_construction = ef_construction
        self.ef_search = ef_search
        self._index = None
        self._available = None

    @property
    def available(self) -> bool:
        if self._available is None:
            try:
                import hnswlib  # noqa: F401

                self._available = True
            except Exception:
                self._available = False
        return bool(self._available)

    def _ensure_index(self) -> bool:
        if not self.available:
            return False
        if self._index is not None:
            return True
        import hnswlib

        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._index = hnswlib.Index(space=self.space, dim=self.dim)
        if self.path.exists():
            self._index.load_index(str(self.path), max_elements=self.max_elements)
        else:
            self._index.init_index(
                max_elements=self.max_elements,
                ef_construction=self.ef_construction,
                M=self.m,
            )
        self._index.set_ef(self.ef_search)
        return True

    def count(self) -> int:
        if not self._ensure_index():
            return 0
        return int(self._index.get_current_count())

    def add(self, labels: Iterable[int], vectors: np.ndarray) -> bool:
        labels_list = [int(label) for label in labels]
        if not labels_list:
            return True
        if not self._ensure_index():
            return False
        arr = np.asarray(vectors, dtype=np.float32)
        if arr.ndim == 1:
            arr = arr.reshape(1, -1)
        if arr.shape[1] != self.dim:
            raise ValueError(f"vector dim mismatch: expected {self.dim}, got {arr.shape[1]}")
        needed = self.count() + len(labels_list)
        if needed > self.max_elements:
            self.max_elements = max(needed, self.max_elements * 2)
            self._index.resize_index(self.max_elements)
        self._index.add_items(arr, labels_list)
        self._index.save_index(str(self.path))
        return True

    def search(self, vector: np.ndarray, top_k: int = 8) -> List[Tuple[int, float]]:
        if not self._ensure_index() or self.count() <= 0:
            return []
        query = np.asarray(vector, dtype=np.float32)
        if query.ndim == 1:
            query = query.reshape(1, -1)
        labels, distances = self._index.knn_query(query, k=min(top_k, self.count()))
        results: List[Tuple[int, float]] = []
        for label, distance in zip(labels[0], distances[0]):
            score = 1.0 - float(distance)
            results.append((int(label), score))
        return results
