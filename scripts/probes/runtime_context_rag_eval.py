#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
from __future__ import annotations

import json
import os
import time
import urllib.request
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PYTHON_BASE = os.getenv("PYTHON_SERVICE_BASE", "http://127.0.0.1:8000").rstrip("/")
JAVA_BASE = os.getenv("JAVA_SERVICE_BASE", "http://127.0.0.1:8081").rstrip("/")
USER_ID = int(os.getenv("RAG_EVAL_USER_ID", "1") or "1")

SETUP_TURNS = [
    "小智，我最喜欢喝茉莉花茶。",
    "小智，后天上午九点我要去社区医院复查。",
    "小智，昨天是邻居老张帮我买的菜。",
    "小智，我孙女周末要来看我。",
    "小智，我最近想少吃甜的。",
]

CASES = [
    {
        "id": "context_1",
        "kind": "context",
        "prompt": "小智，我最喜欢喝什么？",
        "answer_keywords": ["茉莉花茶"],
    },
    {
        "id": "context_2",
        "kind": "context",
        "prompt": "小智，我后天上午要去哪里复查？",
        "answer_keywords": ["社区医院", "复查"],
    },
    {
        "id": "context_3",
        "kind": "context",
        "prompt": "小智，昨天是谁帮我买的菜？",
        "answer_keywords": ["老张"],
    },
    {
        "id": "context_4",
        "kind": "context",
        "prompt": "小智，周末是谁要来看我？",
        "answer_keywords": ["孙女"],
    },
    {
        "id": "context_5",
        "kind": "context",
        "prompt": "小智，我最近想少吃什么？",
        "answer_keywords": ["甜"],
    },
    {
        "id": "rag_1",
        "kind": "rag",
        "prompt": "小智，我女儿电话是多少？",
        "answer_keywords": ["李女士", "13800000001"],
        "rag_keywords": ["李女士", "13800000001"],
    },
    {
        "id": "rag_2",
        "kind": "rag",
        "prompt": "小智，我早上几点吃缬沙坦？",
        "answer_keywords": ["08:00", "缬沙坦"],
        "rag_keywords": ["08:00", "缬沙坦"],
    },
    {
        "id": "rag_3",
        "kind": "rag",
        "prompt": "小智，我最近血压记录是什么？",
        "answer_keywords": ["136/84", "血压"],
        "rag_keywords": ["136/84", "血压"],
    },
    {
        "id": "rag_4",
        "kind": "rag",
        "prompt": "小智，头晕的时候一般先怎么做？",
        "answer_keywords": ["坐下", "休息"],
        "rag_keywords": ["头晕", "坐下"],
    },
    {
        "id": "rag_5",
        "kind": "rag",
        "prompt": "小智，外面公园很热闹通常可能是什么情况？",
        "answer_keywords": ["节日", "活动", "广场舞", "集市"],
        "rag_keywords": ["热闹", "节日", "活动"],
    },
]


def json_request(method: str, url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def get_latest_event_id() -> int:
    body = json_request("GET", f"{PYTHON_BASE}/v1/runtime/events/poll?since=0&limit=1")
    return int(body.get("latest", 0) or 0)


def send_turn(text: str, since: int) -> tuple[dict, int, int]:
    started = time.time()
    json_request("POST", f"{PYTHON_BASE}/v1/runtime/wake-text", {"text": text})
    deadline = time.time() + 120
    cursor = since
    while time.time() < deadline:
        body = json_request("GET", f"{PYTHON_BASE}/v1/runtime/events/poll?since={cursor}&limit=50")
        events = body.get("events") or []
        latest = int(body.get("latest", cursor) or cursor)
        for event in events:
            cursor = max(cursor, int(event.get("id", cursor) or cursor))
            if event.get("type") != "conversation":
                continue
            data = event.get("data") or {}
            elapsed_ms = round((time.time() - started) * 1000)
            return data, latest, elapsed_ms
        cursor = latest
        time.sleep(0.5)
    raise TimeoutError(f"timed out waiting for conversation event: {text}")


def search_rag(prompt: str, session_id: int | None) -> list[dict]:
    payload = {
        "userId": USER_ID,
        "sessionId": session_id,
        "query": prompt.replace("小智，", "").replace("小智", "").strip(),
        "scope": "hybrid",
        "limit": 3,
    }
    body = json_request("POST", f"{JAVA_BASE}/api/rag/search", payload)
    cards = body.get("cards")
    return cards if isinstance(cards, list) else []


def hit_keywords(text: str, keywords: list[str]) -> bool:
    target = str(text or "")
    return any(word in target for word in keywords)


def main() -> int:
    log_dir = PROJECT_ROOT / "var" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d_%H%M%S")
    jsonl_path = log_dir / f"runtime_context_rag_eval_{stamp}.jsonl"
    summary_path = log_dir / f"runtime_context_rag_eval_{stamp}.md"

    cursor = get_latest_event_id()
    session_id = None

    for prompt in SETUP_TURNS:
        data, cursor, _ = send_turn(prompt, cursor)
        session_id = data.get("session_id") or session_id
        print(f"[setup] {prompt} -> {str(data.get('response', ''))[:50]}")

    rows = []
    with jsonl_path.open("w", encoding="utf-8") as fh:
        for idx, case in enumerate(CASES, start=1):
            data, cursor, elapsed_ms = send_turn(case["prompt"], cursor)
            session_id = data.get("session_id") or session_id
            answer = str(data.get("response", "")).strip()
            rag_cards = search_rag(case["prompt"], session_id) if case["kind"] == "rag" else []
            rag_text = " ".join(
                f"{card.get('title', '')} {card.get('cardText', '')}"
                for card in rag_cards
                if isinstance(card, dict)
            )
            answer_hit = hit_keywords(answer, case["answer_keywords"])
            rag_hit = True
            if case["kind"] == "rag":
                rag_hit = hit_keywords(rag_text, case.get("rag_keywords", []))
            verdict = "pass" if answer_hit and rag_hit else "weak"
            row = {
                "index": idx,
                "case_id": case["id"],
                "kind": case["kind"],
                "prompt": case["prompt"],
                "answer": answer,
                "answer_hit": answer_hit,
                "rag_hit": rag_hit,
                "rag_cards": rag_cards,
                "elapsed_ms": elapsed_ms,
                "verdict": verdict,
            }
            rows.append(row)
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
            fh.flush()
            print(f"[{idx:02d}/10] {case['id']} {verdict} {elapsed_ms}ms")

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["verdict"]] = counts.get(row["verdict"], 0) + 1
    avg_ms = round(sum(row["elapsed_ms"] for row in rows) / len(rows))

    lines = [
        "# 运行时上下文与 RAG 10题评测",
        "",
        f"- Python 服务: `{PYTHON_BASE}`",
        f"- Java 服务: `{JAVA_BASE}`",
        f"- 用户: `{USER_ID}`",
        f"- 会话: `{session_id}`",
        f"- 结果统计: {counts}",
        f"- 平均单题: {avg_ms} ms",
        f"- JSONL: `{jsonl_path}`",
        "",
        "## 弱项样例",
    ]
    weak_rows = [row for row in rows if row["verdict"] != "pass"][:10]
    if not weak_rows:
        lines.append("- 10 题全部命中预期关键词。")
    for row in weak_rows:
        lines.append(
            f"- {row['case_id']}: {row['prompt']} -> `{row['answer'][:120]}` "
            f"(answer_hit={row['answer_hit']}, rag_hit={row['rag_hit']})"
        )
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"jsonl": str(jsonl_path), "summary": str(summary_path), "counts": counts, "avg_ms": avg_ms}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
