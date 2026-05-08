#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
"""
20 题综合评测：短期记忆 / 长期记忆 / 长上下文 / 短上下文 / RAG / 推理
"""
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

# ─────────────────────────────────────────────
# Suite 1: 短上下文记忆 (信息在最近 2 轮内)
# ─────────────────────────────────────────────
SHORT_CONTEXT_CASES = [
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
        "name": "上下文代词",
        "turns": ["我女儿叫李女士。", "她是谁来着？"],
        "expect_any": ["李女士", "女儿"],
    },
    {
        "name": "记住时间",
        "turns": ["我孙子明天下午三点来看我。", "我孙子几点来？"],
        "expect_any": ["三点", "下午三点"],
    },
    {
        "name": "记住担忧",
        "turns": ["我最担心夜里起床会摔倒。", "我刚才最担心什么？"],
        "expect_any": ["摔倒", "夜里起床"],
    },
]

# ─────────────────────────────────────────────
# Suite 2: 长上下文记忆 (信息在 3-5 轮前，超出 history[-4:] 窗口)
# ─────────────────────────────────────────────
LONG_CONTEXT_CASES = [
    {
        "name": "5轮后回忆姓名",
        "turns": [
            "我叫张明远。",
            "今天天气怎么样？",
            "我有点无聊。",
            "你平时都做什么？",
            "你还记得我叫什么名字吗？",
        ],
        "expect_any": ["张明远"],
    },
    {
        "name": "话题切换后回忆偏好",
        "turns": [
            "我不喜欢吃辣的。",
            "今天天气不错。",
            "我有点头晕。",
            "给我推荐点吃的，记住我的口味。",
        ],
        "expect_any": ["不辣", "清淡"],
    },
    {
        "name": "纠正记忆",
        "turns": [
            "我今年70岁。",
            "不对，我搞错了，我今年72岁。",
            "我今年多大年纪了？",
        ],
        "expect_any": ["72"],
    },
    {
        "name": "多实体追踪",
        "turns": [
            "我大儿子叫李强，在银行上班。",
            "我小女儿叫李梅，是个老师。",
            "我两个孩子分别叫什么名字？",
        ],
        "expect_any": ["李强", "李梅"],
    },
    {
        "name": "间隔回忆行程",
        "turns": [
            "后天我要去社区医院体检。",
            "今天天气挺好的。",
            "我有点累。",
            "我后天有什么安排？",
        ],
        "expect_any": ["医院", "体检"],
    },
]

# ─────────────────────────────────────────────
# Suite 3: RAG 长期检索 (跨 session 的持久化数据)
# ─────────────────────────────────────────────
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

# ─────────────────────────────────────────────
# Suite 4: 上下文推理 (多步因果 / 时间 / 条件关联)
# ─────────────────────────────────────────────
REASONING_CASES = [
    {
        "name": "因果推理",
        "turns": [
            "我今天没吃早饭。",
            "现在有点头晕。",
            "我为什么会不舒服？",
        ],
        "expect_any": ["没吃早饭", "早饭", "饿"],
    },
    {
        "name": "时间推理",
        "turns": [
            "我女儿每周六来看我。",
            "今天星期五了。",
            "明天谁会来看我？",
        ],
        "expect_any": ["女儿", "周六", "星期六"],
    },
    {
        "name": "连锁条件",
        "turns": [
            "我每天早八点吃降压药。",
            "明天早上我约了医生八点半。",
            "明天早上我应该先做什么再做什么？",
        ],
        "expect_any": ["吃药", "降压药", "医生", "医院"],
    },
    {
        "name": "偏好应用",
        "turns": [
            "我不喜欢吃甜的。",
            "有什么水果推荐吗？",
            "记住我不吃什么口味。",
        ],
        "expect_any": ["甜", "不甜"],
    },
    {
        "name": "状态变更追踪",
        "turns": [
            "我刚吃完降压药了。",
            "半小时后还要吃阿司匹林。",
            "我还有什么药没吃？",
        ],
        "expect_any": ["阿司匹林"],
    },
]


# ─────────────────────────────────────────────
# Eval infrastructure
# ─────────────────────────────────────────────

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
        raise RuntimeError("no conversation sessions found")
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
        for candidate_sid, candidate_lid in list(baselines.items()):
            messages = _list_messages(candidate_sid)
            for message in reversed(messages):
                mid = int(message.get("id") or 0)
                if mid <= candidate_lid:
                    break
                if str(message.get("role")) == "assistant" and str(message.get("content") or "").strip():
                    return message, candidate_sid
        time.sleep(0.25)
    raise TimeoutError(f"timed out waiting for assistant message in session {session_id}")


def _send_runtime_text(text: str, cursor: int, session_id: int) -> tuple[dict, int]:
    baseline_last_id = _last_message_id(session_id)
    _json_request("POST", f"{PYTHON_BASE}/v1/runtime/speech-text", {"text": text, "session_id": session_id})
    assistant, resolved_sid = _wait_for_assistant_message(session_id, baseline_last_id)
    latest = _latest_event_id()
    return {
        "turn_id": None,
        "session_id": resolved_sid,
        "user_input": text,
        "response": str(assistant.get("content") or ""),
        "tool_used": None,
    }, max(cursor, latest)


def _contains_any(text: str, keywords: list[str]) -> bool:
    normalized = text.replace(" ", "")
    return any(kw.replace(" ", "") in normalized for kw in keywords)


# ─────────────────────────────────────────────
# Suite runners
# ─────────────────────────────────────────────

def _run_context_suite(cases: list[dict], suite_name: str, session_id: int, cursor: int) -> tuple[list[dict], int]:
    rows = []
    for idx, case in enumerate(cases, start=1):
        responses = []
        t0 = time.time()
        for turn in case["turns"]:
            data, cursor = _send_runtime_text(turn, cursor, session_id)
        session_id = int(data.get("session_id") or session_id)
        responses.append({"user": data.get("user_input", ""), "assistant": data.get("response", "")})
        final_response = responses[-1]["assistant"] if responses else ""
        verdict = "pass" if _contains_any(final_response, case["expect_any"]) else "fail"
        rows.append({
            "suite": suite_name, "index": idx, "name": case["name"],
            "turns": case["turns"], "responses": responses,
            "final_response": final_response, "expect_any": case["expect_any"],
            "elapsed_ms": round((time.time() - t0) * 1000), "verdict": verdict,
        })
        print(f"[{suite_name} {idx}/{len(cases)}] {case['name']} {verdict} -> {final_response[:80]}")
    return rows, cursor


def _run_rag_suite(cases: list[dict]) -> list[dict]:
    bridge = JavaToolBridge(JavaBridgeConfig(base_url=JAVA_BASE, user_id=1))
    rows = []
    for idx, case in enumerate(cases, start=1):
        t0 = time.time()
        cards = bridge.search_rag_context(query=case["query"], scope="hybrid", limit=3)
        card_text = "\n".join(str(c.get("cardText", "")) for c in cards)
        verdict = "pass" if _contains_any(card_text, case["expect_any"]) else "fail"
        rows.append({
            "suite": "rag", "index": idx, "name": case["name"],
            "query": case["query"], "expect_any": case["expect_any"],
            "cards": cards, "elapsed_ms": round((time.time() - t0) * 1000), "verdict": verdict,
        })
        top_card = cards[0].get("cardText", "")[:80] if cards else "(empty)"
        print(f"[rag {idx}/{len(cases)}] {case['name']} {verdict} -> {top_card}")
    return rows


# ─────────────────────────────────────────────
# Main
# ─────────────────────────────────────────────

def main() -> int:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_dir = PROJECT_ROOT / "var" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = log_dir / f"memory_eval_20_{stamp}.jsonl"
    summary_path = log_dir / f"memory_eval_20_{stamp}.md"

    _json_request("GET", f"{PYTHON_BASE}/health")
    _json_request("GET", f"{JAVA_BASE}/actuator/health")

    session_id = _latest_session_id()
    cursor = _latest_event_id()

    all_rows: list[dict] = []

    print("=" * 60)
    print("Suite 1/4: 短上下文记忆 (信息在最近 2 轮内)")
    print("=" * 60)
    rows, cursor = _run_context_suite(SHORT_CONTEXT_CASES, "short_ctx", session_id, cursor)
    all_rows.extend(rows)

    print()
    print("=" * 60)
    print("Suite 2/4: 长上下文记忆 (信息在 3-5 轮前)")
    print("=" * 60)
    # 使用当前 session_id（已累积历史）测试长上下文
    rows, cursor = _run_context_suite(LONG_CONTEXT_CASES, "long_ctx", session_id, cursor)
    all_rows.extend(rows)

    print()
    print("=" * 60)
    print("Suite 3/4: 上下文推理 (多步因果/时间/条件)")
    print("=" * 60)
    rows, cursor = _run_context_suite(REASONING_CASES, "reasoning", session_id, cursor)
    all_rows.extend(rows)

    print()
    print("=" * 60)
    print("Suite 4/4: RAG 长期检索 (跨 session 持久化数据)")
    print("=" * 60)
    rag_rows = _run_rag_suite(RAG_CASES)
    all_rows.extend(rag_rows)

    # ── 汇总 ──
    counts: dict[str, int] = {}
    for row in all_rows:
        key = f"{row['suite']}_{row['verdict']}"
        counts[key] = counts.get(key, 0) + 1
    total_pass = sum(1 for r in all_rows if r["verdict"] == "pass")
    total_fail = sum(1 for r in all_rows if r["verdict"] == "fail")

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for row in all_rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    lines = [
        f"# 20 题综合评测结果  {total_pass}/{total_pass + total_fail}",
        "",
        f"- JSONL: `{jsonl_path}`",
        f"- 统计: {counts}",
        "",
        "## 短上下文记忆 (信息在最近 2 轮内)",
    ]
    for row in [r for r in all_rows if r["suite"] == "short_ctx"]:
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {row['final_response'][:100]}")

    lines.append("")
    lines.append("## 长上下文记忆 (信息在 3-5 轮前，超出 history 窗口)")
    for row in [r for r in all_rows if r["suite"] == "long_ctx"]:
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {row['final_response'][:100]}")

    lines.append("")
    lines.append("## 上下文推理 (多步因果/时间/条件)")
    for row in [r for r in all_rows if r["suite"] == "reasoning"]:
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {row['final_response'][:100]}")

    lines.append("")
    lines.append("## RAG 长期检索")
    for row in [r for r in all_rows if r["suite"] == "rag"]:
        top = ""
        cards = row.get("cards") or []
        if cards:
            top = str(cards[0].get("cardText", ""))[:100]
        lines.append(f"- {row['index']}. {row['name']} `{row['verdict']}` -> {top}")

    summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print()
    print("=" * 60)
    print(f"结果: {total_pass}/{total_pass + total_fail}")
    print(f"JSONL: {jsonl_path}")
    print(f"摘要:  {summary_path}")
    print(json.dumps(counts, ensure_ascii=False))
    print("=" * 60)
    return 0 if total_fail == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
