from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Dict, List, Sequence, Tuple

import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer

from app.voice.types import MaskEntity, MaskResult


PROJECT_ROOT = Path(__file__).resolve().parents[4]
DEFAULT_MODEL_DIR = PROJECT_ROOT / "models" / "privacy-ner-onnx"

PRIVACY_LABELS = {"name", "address", "mobile", "email", "QQ", "vx", "id_card"}
CITY_BLACKLIST = {
    "西安", "北京", "上海", "广州", "深圳", "成都", "武汉", "杭州", "南京",
    "重庆", "天津", "苏州", "长沙", "郑州", "东莞", "青岛", "沈阳", "宁波",
    "昆明", "大连", "厦门", "福州", "无锡", "合肥", "济南", "佛山", "南通",
    "哈尔滨", "石家庄", "太原", "兰州", "贵阳", "海口", "西宁", "拉萨",
    "南宁", "银川", "乌鲁木齐", "呼和浩特", "温州", "常州", "徐州", "烟台",
    "内江", "珠海", "中山", "惠州", "泉州",
}

REGEX_RULES: Sequence[Tuple[str, re.Pattern[str]]] = [
    ("id_card", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")),
    ("credential", re.compile(r"(?:账号|账户|用户名|登录名|密码|口令|验证码|user(?:name)?|account|password|passcode|code)\s*(?:是|为|:|：)?\s*([^\s，。！？,;；]{3,64})", re.IGNORECASE)),
    ("name_title", re.compile(r"[一-鿿]{1,3}(?:阿姨|大爷|大叔|大妈|叔叔|奶奶|爷爷|医生|老师|师傅|教授|警官|先生|女士|小姐|兄弟|妹子|哥|姐|嫂|弟|妹)(?=[一-鿿说去在到被把让给叫请跟和与了着的,，。！？\s]|$)")),
    ("name_generic", re.compile(r"(?:我叫|我是|他叫|他是|她叫|她是|名叫|姓名是|这是)[一-鿿]{2,3}")),
]


class MaskModule:
    """隐私脱敏模块：正则 + ONNX NER (INT8) 组合。"""

    def __init__(
        self,
        model_dir: str | Path = DEFAULT_MODEL_DIR,
        model_filename: str = "model_quantized.onnx",
        enable_onnx: bool = True,
    ) -> None:
        self.model_dir = Path(model_dir)
        self.model_filename = model_filename
        self.enable_onnx = enable_onnx

        self._tokenizer = None
        self._session = None
        self._id2label: Dict[int, str] = {}
        self._active_model_name = "regex"

        if self.enable_onnx:
            self._load_onnx_model()

    @property
    def model_name(self) -> str:
        return self._active_model_name

    def mask(self, text: str) -> MaskResult:
        raw_text = str(text or "")
        regex_entities = self._regex_extract(raw_text)
        ner_entities = self._onnx_extract(raw_text) if self._session is not None else []

        merged = self._merge_entities(regex_entities, ner_entities)
        masked_text, mask_map = self._apply_masks(raw_text, merged)
        return MaskResult(
            original_text=raw_text,
            masked_text=masked_text,
            mask_map=mask_map,
            entities=merged,
            model_name=self.model_name,
        )

    @staticmethod
    def unmask(text: str, mask_map: Dict[str, Dict[str, str]]) -> str:
        restored = str(text or "")
        for tag, payload in mask_map.items():
            restored = restored.replace(tag, payload.get("entity", ""))
        return restored

    def _load_onnx_model(self) -> None:
        model_path = self.model_dir / self.model_filename
        config_path = self.model_dir / "config.json"
        if not model_path.exists() or not config_path.exists():
            return

        with open(config_path, "r", encoding="utf-8") as f:
            cfg = json.load(f)

        self._id2label = {int(k): v for k, v in (cfg.get("id2label") or {}).items()}
        self._tokenizer = AutoTokenizer.from_pretrained(str(self.model_dir))
        self._session = ort.InferenceSession(str(model_path), providers=["CPUExecutionProvider"])
        self._active_model_name = f"onnx-int8:{model_path.name}+regex"

    def _onnx_extract(self, text: str) -> List[MaskEntity]:
        if not text.strip() or self._session is None or self._tokenizer is None:
            return []

        encoded = self._tokenizer(
            text,
            return_tensors="np",
            truncation=True,
            max_length=512,
            return_offsets_mapping=True,
        )
        offsets = np.array(encoded.pop("offset_mapping"))[0]
        feed = {
            "input_ids": encoded["input_ids"].astype(np.int64),
            "attention_mask": encoded["attention_mask"].astype(np.int64),
            "token_type_ids": encoded.get("token_type_ids", np.zeros_like(encoded["input_ids"])).astype(np.int64),
        }
        logits = self._session.run(None, feed)[0][0]
        pred_ids = np.argmax(logits, axis=-1)

        entities: List[MaskEntity] = []
        cur_type = ""
        cur_start = -1
        cur_end = -1

        def flush() -> None:
            nonlocal cur_type, cur_start, cur_end
            if cur_start < 0 or cur_end <= cur_start:
                cur_type = ""
                cur_start = -1
                cur_end = -1
                return
            value = text[cur_start:cur_end]
            if value and value not in CITY_BLACKLIST and cur_type in PRIVACY_LABELS:
                entities.append(
                    MaskEntity(entity=value, entity_type=cur_type, start=cur_start, end=cur_end)
                )
            cur_type = ""
            cur_start = -1
            cur_end = -1

        for idx, pred_id in enumerate(pred_ids):
            label = self._id2label.get(int(pred_id), "O")
            span_start, span_end = int(offsets[idx][0]), int(offsets[idx][1])

            if span_start == span_end:
                continue
            if label == "O" or "-" not in label:
                flush()
                continue

            prefix, ent_type = label.split("-", 1)
            if ent_type not in PRIVACY_LABELS:
                flush()
                continue

            if prefix == "B" or cur_type != ent_type or span_start > cur_end:
                flush()
                cur_type = ent_type
                cur_start = span_start
                cur_end = span_end
            elif prefix == "I" and cur_type == ent_type:
                cur_end = max(cur_end, span_end)
            else:
                flush()

        flush()
        return entities

    def _regex_extract(self, text: str) -> List[MaskEntity]:
        results: List[MaskEntity] = []
        occupied = set()

        for label, pattern in REGEX_RULES:
            for match in pattern.finditer(text):
                if label == "name_generic":
                    clean = re.sub(r"^(?:我叫|我是|他叫|他是|她叫|她是|名叫|姓名是|这是)", "", match.group())
                    entity = clean
                    start = match.end() - len(clean)
                    end = match.end()
                    entity_type = "name"
                elif label == "credential" and match.lastindex:
                    entity = match.group(1)
                    start, end = match.start(1), match.end(1)
                    entity_type = "account"
                else:
                    entity = match.group()
                    start, end = match.start(), match.end()
                    if label == "name_title":
                        entity_type = "name"
                    else:
                        entity_type = label

                if not entity or entity in CITY_BLACKLIST:
                    continue
                span = set(range(start, end))
                if occupied.intersection(span):
                    continue
                occupied.update(span)
                results.append(MaskEntity(entity=entity, entity_type=entity_type, start=start, end=end))

        results.sort(key=lambda item: item.start)
        return results

    def _merge_entities(self, regex_entities: List[MaskEntity], ner_entities: List[MaskEntity]) -> List[MaskEntity]:
        merged = list(regex_entities)
        occupied = set()
        for item in regex_entities:
            occupied.update(range(item.start, item.end))

        for item in ner_entities:
            if not item.entity or item.entity in CITY_BLACKLIST:
                continue
            span = set(range(item.start, item.end))
            if occupied.intersection(span):
                continue
            merged.append(item)
            occupied.update(span)

        merged.sort(key=lambda item: item.start)
        return merged

    def _apply_masks(self, text: str, entities: List[MaskEntity]) -> tuple[str, Dict[str, Dict[str, str]]]:
        if not entities:
            return text, {}

        masked = text
        mask_map: Dict[str, Dict[str, str]] = {}
        offset = 0
        for idx, entity in enumerate(entities, start=1):
            tag = f"<mask_{idx}>"
            mask_map[tag] = {"entity": entity.entity, "type": entity.entity_type}

            start = entity.start + offset
            end = entity.end + offset
            masked = masked[:start] + tag + masked[end:]
            offset += len(tag) - (entity.end - entity.start)

        return masked, mask_map
