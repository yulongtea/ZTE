"""
将 SetFit 微调模型拆分为 Body (ONNX) + Head (numpy 权重) 并导出。

用法:
    python export_to_onnx.py

输出:
    models/rbt4_onnx/model.onnx          — Sentence Transformer body (ONNX)
    models/rbt4_onnx/tokenizer.json       — 分词器
    models/rbt4_onnx/config.json          — 模型配置
    models/rbt4_onnx/head_weights.npz     — 分类头权重 (coef, intercept, classes)
"""

import os
import json
import numpy as np
import torch
from pathlib import Path
from setfit import SetFitModel

# ==========================================
# 配置路径
# ==========================================
SETFIT_MODEL_DIR = "/home/yulongtea/zte_project/models/rbt4_local_finetuned_model"
OUTPUT_DIR = "/home/yulongtea/zte_project/models/rbt4_onnx"

os.makedirs(OUTPUT_DIR, exist_ok=True)

# ==========================================
# 1. 加载微调后的 SetFit 模型
# ==========================================
print(f"加载 SetFit 模型: {SETFIT_MODEL_DIR}")
setfit_model = SetFitModel.from_pretrained(SETFIT_MODEL_DIR)
body = setfit_model.model_body   # SentenceTransformer
head = setfit_model.model_head   # LogisticRegression

print(f"  Body: {type(body).__name__}  (embed_dim={body.get_embedding_dimension()})")
print(f"  Head: {type(head).__name__}  (classes={list(head.classes_)})")

# ==========================================
# 2. 导出 Body → ONNX
# ==========================================
print(f"\n导出 Body (SentenceTransformer) → ONNX ...")

# 获取底层 BertModel 和 tokenizer
transformer_module = body[0]       # Transformer module
bert_model = transformer_module.auto_model
tokenizer = body.tokenizer

bert_model.eval()
bert_model.cpu()  # 强制 CPU，避免 CUDA 设备冲突

# 构造 dummy 输入
dummy_text = "帮我量一下血压"
inputs = tokenizer(dummy_text, return_tensors="pt", padding="max_length",
                   max_length=128, truncation=True)

# 导出 ONNX — 只取 last_hidden_state 的 [CLS] 位置
class BertEncoderWrapper(torch.nn.Module):
    """
    封装 BertModel，输出 Mean Pooling 向量 (batch, hidden_dim)
    这种写法会将池化操作直接烧录进 ONNX 图中，端侧无需再用 Numpy 手撕平均池化！
    """
    def __init__(self, bert):
        super().__init__()
        self.bert = bert

    def forward(self, input_ids, attention_mask, token_type_ids):
        out = self.bert(
            input_ids=input_ids,
            attention_mask=attention_mask,
            token_type_ids=token_type_ids
        )
        token_embeddings = out.last_hidden_state
        
        # 将 attention_mask 扩展到相同的维度
        input_mask_expanded = attention_mask.unsqueeze(-1).expand(token_embeddings.size()).float()
        
        # 计算 Mean Pooling
        sum_embeddings = torch.sum(token_embeddings * input_mask_expanded, 1)
        sum_mask = torch.clamp(input_mask_expanded.sum(1), min=1e-9)
        
        return sum_embeddings / sum_mask


wrapper = BertEncoderWrapper(bert_model)

onnx_path = os.path.join(OUTPUT_DIR, "model.onnx")
torch.onnx.export(
    wrapper,
    (inputs["input_ids"], inputs["attention_mask"], inputs["token_type_ids"]),
    onnx_path,
    input_names=["input_ids", "attention_mask", "token_type_ids"],
    output_names=["cls_embedding"],
    dynamic_axes={
        "input_ids": {0: "batch"},
        "attention_mask": {0: "batch"},
        "token_type_ids": {0: "batch"},
        "cls_embedding": {0: "batch"},
    },
    opset_version=14,
    do_constant_folding=True,
)
print(f"  ONNX 模型已保存: {onnx_path}")

# 保存 tokenizer
tokenizer.save_pretrained(OUTPUT_DIR)
print(f"  Tokenizer 已保存至: {OUTPUT_DIR}")

# ==========================================
# 3. 导出 Head → numpy 权重
# ==========================================
print(f"\n导出 Head (LogisticRegression) → numpy 权重 ...")

weights = {
    "coef": head.coef_.astype(np.float32),           # (4, 768)
    "intercept": head.intercept_.astype(np.float32),  # (4,)
    "classes": head.classes_.astype(np.int64),        # (4,)
}
head_path = os.path.join(OUTPUT_DIR, "head_weights.npz")
np.savez(head_path, **weights)
print(f"  分类头权重已保存: {head_path}")
print(f"    coef shape:     {weights['coef'].shape}")
print(f"    intercept shape: {weights['intercept'].shape}")
print(f"    classes:         {weights['classes']}")

# ==========================================
# 4. 验证: 用 ONNX + numpy 复现 SetFit 推理
# ==========================================
print(f"\n验证 ONNX + numpy 推理一致性 ...")

import onnxruntime as ort

session = ort.InferenceSession(onnx_path)
label_map = {0: "闲聊寒暄", 1: "紧急求助", 2: "查询天气", 3: "健康/设备管理"}

test_texts = [
    "今天心情不错。",
    "快帮我叫救护车！",
    "明天会不会下雨？",
    "帮我记录一下血压。",
]

for text in test_texts:
    # ONNX 推理 → [CLS] 向量
    enc = tokenizer(text, return_tensors="np", padding="max_length",
                    max_length=128, truncation=True)
    onnx_out = session.run(
        ["cls_embedding"],
        {
            "input_ids": enc["input_ids"].astype(np.int64),
            "attention_mask": enc["attention_mask"].astype(np.int64),
            "token_type_ids": enc["token_type_ids"].astype(np.int64),
        },
    )[0]  # (1, 768)

    # Head 推理 → logits → argmax
    logits = onnx_out @ weights["coef"].T + weights["intercept"]  # (1, 4)
    pred_id = int(logits.argmax(axis=1)[0])

    # 对比 SetFit 原始预测
    setfit_pred = setfit_model([text])[0].item()

    match = "OK" if pred_id == setfit_pred else "MISMATCH"
    print(f"  [{match}] '{text}'")
    print(f"         ONNX+numpy: {label_map[pred_id]}  |  SetFit: {label_map[setfit_pred]}")

print(f"\n导出完成! 输出目录: {OUTPUT_DIR}")
