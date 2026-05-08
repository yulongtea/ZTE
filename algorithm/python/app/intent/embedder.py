import os
from pathlib import Path
from dataclasses import dataclass
from typing import Optional, Sequence

import numpy as np


@dataclass
class BgeOnnxEmbedder:
    model_dir: str = "models/bge-small-zh-v1.5"
    model_file: str = "model_quantized.onnx"
    max_length: int = 512
    normalize: bool = True
    target_dim: Optional[int] = 768
    batch_size: int = 32

    def __post_init__(self):
        self._tokenizer = None
        self._session = None
        self._project_root = Path(__file__).resolve().parents[4]

    def _resolve_path(self, path: str) -> str:
        if os.path.isabs(path):
            return path
        candidates = [
            Path.cwd() / path,
            self._project_root / path,
        ]
        for candidate in candidates:
            if candidate.exists():
                return str(candidate)
        return str(candidates[-1])

    @property
    def model_path(self) -> str:
        return os.path.join(self._resolve_path(self.model_dir), self.model_file)

    @property
    def tokenizer_path(self) -> str:
        return os.path.join(self._resolve_path(self.model_dir), "tokenizer.json")

    def available(self) -> bool:
        return os.path.exists(self.model_path) and os.path.exists(self.tokenizer_path)

    def _load(self):
        if self._tokenizer is None:
            from tokenizers import Tokenizer
            self._tokenizer = Tokenizer.from_file(self.tokenizer_path)

        if self._session is None:
            import onnxruntime as ort
            configured = os.getenv("BGE_ONNX_PROVIDERS", "CUDAExecutionProvider,CPUExecutionProvider")
            requested = [item.strip() for item in configured.split(",") if item.strip()]
            available = set(ort.get_available_providers())
            providers = [provider for provider in requested if provider in available]
            if not providers:
                providers = ["CPUExecutionProvider"]
            session_options = ort.SessionOptions()
            session_options.enable_cpu_mem_arena = False
            session_options.enable_mem_pattern = False
            session_options.intra_op_num_threads = int(os.getenv("BGE_ONNX_THREADS", "1") or "1")
            self._session = ort.InferenceSession(
                self.model_path,
                sess_options=session_options,
                providers=providers,
            )
            print(f"[BgeOnnxEmbedder] providers={self._session.get_providers()}")

    def embed(self, text: str) -> np.ndarray:
        vecs = self.embed_many([text])
        return vecs[0]

    def embed_many(self, texts: Sequence[str]) -> np.ndarray:
        texts = list(texts)
        if not texts:
            dim = int(self.target_dim or 768)
            return np.zeros((0, dim), dtype=np.float32)

        configured_batch = int(os.getenv("BGE_ONNX_BATCH_SIZE", str(self.batch_size)) or self.batch_size)
        batch_size = max(1, configured_batch)
        if len(texts) > batch_size:
            chunks = []
            for start in range(0, len(texts), batch_size):
                chunk = texts[start:start + batch_size]
                chunks.append(self.embed_many(chunk))
            return np.concatenate(chunks, axis=0)

        self._load()
        enc = self._tokenizer.encode_batch(texts)

        input_ids = np.zeros((len(texts), self.max_length), dtype=np.int64)
        attention_mask = np.zeros((len(texts), self.max_length), dtype=np.int64)

        for i, e in enumerate(enc):
            ids = e.ids[: self.max_length]
            input_ids[i, : len(ids)] = np.asarray(ids, dtype=np.int64)
            attention_mask[i, : len(ids)] = 1

        inputs = {}
        input_names = {i.name for i in self._session.get_inputs()}

        if "input_ids" in input_names:
            inputs["input_ids"] = input_ids
        elif "input" in input_names:
            inputs["input"] = input_ids
        else:
            first = self._session.get_inputs()[0].name
            inputs[first] = input_ids

        if "attention_mask" in input_names:
            inputs["attention_mask"] = attention_mask
        if "token_type_ids" in input_names:
            inputs["token_type_ids"] = np.zeros_like(input_ids, dtype=np.int64)

        outputs = self._session.run(None, inputs)
        out0 = outputs[0]

        if out0.ndim == 2:
            embeddings = out0.astype(np.float32)
        else:
            last_hidden = out0.astype(np.float32)
            mask = attention_mask.astype(np.float32)[:, :, None]
            summed = (last_hidden * mask).sum(axis=1)
            denom = np.clip(mask.sum(axis=1), 1e-6, None)
            embeddings = summed / denom

        if self.normalize:
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            embeddings = embeddings / np.clip(norms, 1e-6, None)

        if self.target_dim is not None and embeddings.shape[1] != self.target_dim:
            if embeddings.shape[1] < self.target_dim:
                pad = np.zeros((embeddings.shape[0], self.target_dim - embeddings.shape[1]), dtype=np.float32)
                embeddings = np.concatenate([embeddings, pad], axis=1)
            else:
                embeddings = embeddings[:, : self.target_dim]

        return embeddings

