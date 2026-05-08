"""新架构冒烟测试（本地可运行，无需云端依赖）。"""
from __future__ import annotations

import json
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))

from app.intent import IntentModule, IntentRouter
from app.mask import MaskModule


def main() -> None:
    intent_module = IntentModule()
    router = IntentRouter()
    mask_module = MaskModule()

    samples = [
        "小美，帮我看看内江明天会不会下雨。",
        "我突然胸口很疼，快叫救护车！",
        "提醒我晚上八点吃降压药。",
    ]

    for text in samples:
        intent = intent_module.classify(text)
        route = router.route(text, intent)
        mask = mask_module.mask(text)

        payload = {
            "text": text,
            "intent": {
                "label": intent.label_name,
                "confidence": intent.confidence,
                "scores": intent.scores,
            },
            "route": {
                "needs_cloud": route.needs_cloud,
                "reason": route.reason,
            },
            "masked_text": mask.masked_text,
            "mask_map": mask.mask_map,
            "mask_model": mask.model_name,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
