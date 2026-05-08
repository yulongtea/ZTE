#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
from __future__ import annotations

import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ALGO_PYTHON = PROJECT_ROOT / "algorithm" / "python"
if str(ALGO_PYTHON) not in sys.path:
    sys.path.insert(0, str(ALGO_PYTHON))

from app.integration.event_bridge import JavaBridgeConfig, JavaToolBridge  # noqa: E402


PYTHON_BASE = "http://127.0.0.1:8000"
JAVA_BASE = "http://127.0.0.1:8081"

CONTEXT_CASES = [
    {
        "name": "记住姓名",
        "turns": ["我叫王建国。", "你还记得我叫什么吗？"],
        "expect_any": ["王建国"],
    },
    {
        "name": "记住兴趣",
        "turns": ["我喜欢下象棋。", "我刚才说我喜欢什么？"],
        "expect_any": ["下象棋", "象棋"],
    },
    {
        "name": "记住行程",
        "turns": ["今天下午我要去医院复查。", "你帮我重复一下我下午要做什么。"],
        "expect_any": ["医院", "复查"],
    },
    {
        "name": "记住担忧",
        "turns": ["我最担心夜里起床会摔倒。", "我刚才最担心什么？"],
        "expect_any": ["摔倒", "夜里起床"],
    },
    {
        "name": "上下文代词",
        "turns": ["我女儿叫李女士。", "她是谁来着？"],
        "expect_any": ["李女士", "女儿"],
    },
]

RAG_CASES = [
    {
        "name": "联系人检索",
        "query": "我女儿电话是多少",
        "expect_any": ["李女士", "13800000001"],
    },
    {
        "name": "提醒检索",
        "query": "我每天几点吃降压药",
        "expect_any": ["08:00", "早上 8", "早上8"],
    },
    {
        "name": "健康记录检索",
        "query": "我最近血压记录是多少",
        "expect_any": ["136/84", "血压"],
    },
    {
        "name": "知识库检索",
        "query": "我头晕了该怎么办",
        "expect_any": ["坐下", "休息", "家属", "医生"],
    },
    {
        "name": "场景知识检索",
        "query": "外面公园为什么这么热闹",
        "expect_any": ["节日", "活动", "广场舞", "集市"],
    },
]


def _json_request(method: str, url: str, payload: dict | None = None) -> dict:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url=url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _latest_event_id() -> int:
    data = _json_request("GET", f"{PYTHON_BASE}/v1/runtime/events/poll?since=0&limit=1")
    return int(data.get("latest", 0))


def _latest_session_id() -> int:
    sessions = _json_request("GET", f"{JAVA_BASE}/api/users/1/sessions")
    if not sessions:
        raise RuntimeError("no conversation sessions found in Java service")
    return int(sessions[0]["id"])


def _list_messages(session_id: int) -> list[dict]:
    return _json_request("GET", f"{JAVA_BASE}/api/sessions/{session_id}/messages")


def _last_message_id(session_id: int) -> int:
    messages = _list_messages(session_id)
    if not messages:
        return 0
    return int(messages[-1].get("id") or 0)


def _wait_for_assistant_message(session_id: int, baseline_last_id: int, timeout_s: float = 60.0) -> tuple[dict, int]:
    deadline = time.time() + timeout_s
    baselines = {session_id: baseline_last_id}
    while time.time() < deadline:
        latest_session_id = _latest_session_id()
        if latest_session_id not in baselines:
            baselines[latest_session_id] = _last_message_id(latest_session_id)
        for candidate_session_id, candidate_last_id in list(baselines.items()):
            messages = _list_messages(candidate_session_id)
            for message in reversed(messages):
                message_id = int(message.get("id") or 0)
                if message_id <= candidate_last_id:
                    break
                if str(message.get("role")) == "assistant" and str(message.get("content") or "").strip():
                    return message, candidate_session_id
        time.sleep(0.25)
    raise TimeoutError("timed out waiting for assistant message in Java session")


def _send_runtime_text(text: str, cursor: int, session_id: int) -> tuple[dict, int]:
    baseline_last_id = _last_message_id(session_id)
    _json_request("POST", f"{PYTHON_BASE}/v1/runtime/speech-text", {"text": text})
    assistant, resolved_session_id = _wait_for_assistant_message(session_id, baseline_last_id)
    latest = _latest_event_id()
    return {
        "turn_id": None,
        "session_id": resolved_session_id,
        "user_input": text,
        "response": str(assistant.get("content") or ""),
        "tool_used": None,
        "audio_b64": None,
    }, max(cursor, latest)


def _contains_any(text: str, keywords: list[str]) -> bool:
    normalized = text.replace(" ", "")
    return any(keyword.replace(" ", "") in normalized for keyword in keywords)


def _run_context_suite() -> list[dict]:
    rows: list[dict] = []
    session_id = _latest_session_id()
    cursor = _latest_event_id()
    for idx, case in enumerate(CONTEXT_CASES, start=1):
        responses = []
        t0 = time.time()
        for turn in case["turns"]:
            data, cursor = _send_runtime_text(turn, cursor, session_id)
            session_id = int(data.get("session_id") or session_id)
            responses.append(
                {
                    "user": data.get("user_input", ""),
                    "assistant": data.get("response", ""),
                }
            )
        final_response = responses[-1]["assistant"] if responses else ""
        verdict = "pass" if _contains_any(final_response, case["expect_any"]) else "fail"
        rows.append(
            {
                "suite": "context",
                "index": idx,
                "name": case["name"],
                "turns": case["turns"],
                "responses": responses,
                "final_response": final_response,
                "expect_any": case["expect_any"],
                "elapsed_ms": round((time.time() - t0) * 1000),
                "verdict": verdict,
            }
        )
        print(f"[context {idx}/5] {case['name']} {verdict}")
    return rows


def _run_rag_suite() -> list[dict]:
    bridge = JavaToolBridge(JavaBridgeConfig(base_url=JAVA_BASE, user_id=1))
    rows: list[dict] = []
    for idx, case in enumerate(RAG_CASES, start=1):
        t0 = time.time()
        cards = bridge.search_rag_context(query=case["query"], scope="hybrid", limit=3)
        card_text = "\n".join(str(card.get("cardText", "")) for card in cards)
        verdict = "pass" if _contains_any(card_text, case["expect_any"]) else "fail"
        rows.append(
            {
                "suite": "rag",
                "index": idx,
                "name": case["name"],
                "query": case["query"],
                "expect_any": case["expect_any"],
                "cards": cards,
                "elapsed_ms": round((time.time() - t0) * 1000),
                "verdict": verdict,
            }
        )
        print(f"[rag {idx}/5] {case['name']} {verdict}")
    return rows


def main() -> int:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_dir = PROJECT_ROOT / "var" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = log_dir / f"context_rag_eval_{stamp}.jsonl"
    summary_path = log_dir / f"context_rag_eval_{stamp}.md"

    _json_request("GET", f"{PYTHON_BASE}/health")
    _json_request("GET", f"{JAVA_BASE}/actuator/health")

    rows = _run_context_suite() + _run_rag_suite()
    counts: dict[str, int] = {}
    for row in rows:
        key = f"{row['suite']}_{row['verdict']}"
        counts[key] = counts.get(key, 0) + 1

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    lines = [
        "# 上下文与 RAG 10题评测",
        "",
        f"- JSONL: `{jsonl_path}`",
        f"- 结果统计: {counts}",
        "",
        "## Context",
    ]
    for row in [item for item in rows if item["suite"] == "context"]:
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {row['final_response'][:120]}")
    lines.append("")
    lines.append("## RAG")
    for row in [item for item in rows if item["suite"] == "rag"]:
        preview = ""
        cards = row.get("cards") or []
        if cards:
            preview = str(cards[0].get("cardText", ""))[:120]
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {preview}")
    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"jsonl": str(jsonl_path), "summary": str(summary_path), "counts": counts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
