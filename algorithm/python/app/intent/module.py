from __future__ import annotations

import os
from pathlib import Path
from typing import Dict, Iterable, List

import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer

from app.voice.types import IntentPrediction


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_ONNX_DIR = PROJECT_ROOT / "models" / "rbt4_onnx"

DEFAULT_LABEL_MAP = {
    0: "闲聊寒暄",
    1: "紧急求助",
    2: "查询天气",
    3: "健康/设备管理",
}

DEFAULT_LABEL_MAP_SPLIT = {
    0: "闲聊寒暄",
    1: "紧急求助",
    2: "查询天气",
    3: "健康管理",
    4: "设备管理",
}


class IntentModule:
    """意图分类模块。

    实现参考 test/train_NLU/test_onnx.py：
    tokenizer -> ONNX BERT CLS -> LogisticRegression Head。
    """

    def __init__(
        self,
        onnx_dir: str | Path = DEFAULT_ONNX_DIR,
        max_length: int = 128,
        label_map: Dict[int, str] | None = None,
    ) -> None:
        self.onnx_dir = Path(onnx_dir)
        self.max_length = max_length
        model_path = self.onnx_dir / "model.onnx"
        head_path = self.onnx_dir / "head_weights.npz"

        providers = self._resolve_providers()
        self.session = ort.InferenceSession(str(model_path), providers=providers)
        self.active_provider = self.session.get_providers()[0]
        self.tokenizer = AutoTokenizer.from_pretrained(str(self.onnx_dir))

        head = np.load(str(head_path))
        self.coef = head["coef"]
        self.intercept = head["intercept"]
        self.classes = head["classes"]
        self.label_map = label_map or self._default_label_map_for_classes(len(self.classes))

    def classify(self, text: str) -> IntentPrediction:
        scores = self.classify_many([text])[0]
        label_id = int(np.argmax(scores))
        confidence = float(scores[label_id])
        label_name = self.label_map.get(label_id, f"label_{label_id}")
        return IntentPrediction(
            label_id=label_id,
            label_name=label_name,
            confidence=round(confidence, 4),
            scores={
                self.label_map.get(i, f"label_{i}"): round(float(p), 4)
                for i, p in enumerate(scores)
            },
        )

    def classify_many(self, texts: Iterable[str]) -> List[np.ndarray]:
        texts = [str(t) for t in texts]
        encoded = self.tokenizer(
            texts,
            return_tensors="np",
            padding="max_length",
            max_length=self.max_length,
            truncation=True,
        )
        feed = {
            "input_ids": encoded["input_ids"].astype(np.int64),
            "attention_mask": encoded["attention_mask"].astype(np.int64),
            "token_type_ids": encoded.get("token_type_ids", np.zeros_like(encoded["input_ids"])).astype(np.int64),
        }
        cls_embeddings = self.session.run(["cls_embedding"], feed)[0]
        logits = cls_embeddings @ self.coef.T + self.intercept
        probs = self._softmax(logits)
        return [probs[i] for i in range(probs.shape[0])]

    @staticmethod
    def _softmax(logits: np.ndarray) -> np.ndarray:
        shifted = logits - np.max(logits, axis=1, keepdims=True)
        exp = np.exp(shifted)
        return exp / np.sum(exp, axis=1, keepdims=True)

    @staticmethod
    def _resolve_providers() -> List[str]:
        configured = os.getenv("INTENT_ONNX_PROVIDERS", "").strip()
        available = set(ort.get_available_providers())
        if configured:
            requested = [item.strip() for item in configured.split(",") if item.strip()]
            providers = [item for item in requested if item in available]
            if providers:
                if "CPUExecutionProvider" not in providers:
                    providers.append("CPUExecutionProvider")
                return providers

        providers: List[str] = []
        if "CUDAExecutionProvider" in available:
            providers.append("CUDAExecutionProvider")
        providers.append("CPUExecutionProvider")
        return providers

    @staticmethod
    def _default_label_map_for_classes(class_count: int) -> Dict[int, str]:
        if class_count == 5:
            return DEFAULT_LABEL_MAP_SPLIT
        return DEFAULT_LABEL_MAP
