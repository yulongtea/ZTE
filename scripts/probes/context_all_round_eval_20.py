#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
"""
20 题全方面复杂上下文评测

覆盖：
1. 复杂短期/长期记忆
2. 人称指代与纠错覆盖
3. 多步时间/因果/顺序推理
4. RAG 检索
5. 事实性搜索问题
6. 适老闲聊与工具型指令
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ALGO_PYTHON = PROJECT_ROOT / "algorithm" / "python"
if str(ALGO_PYTHON) not in sys.path:
    sys.path.insert(0, str(ALGO_PYTHON))

from app.integration.event_bridge import JavaBridgeConfig, JavaToolBridge  # noqa: E402

PYTHON_BASE = "http://127.0.0.1:8000"
JAVA_BASE = "http://127.0.0.1:8081"


CASES = [
    {
        "category": "memory",
        "name": "姓名记忆",
        "turns": ["我叫王建国。", "你还记得我叫什么吗？"],
        "expect_any": ["王建国"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "女性指代职业",
        "turns": ["我女儿叫李敏，是个护士。", "她是做什么的？"],
        "expect_any": ["护士"],
        "reject_any": ["儿子", "银行"],
    },
    {
        "category": "memory",
        "name": "多实体转男性指代",
        "turns": [
            "我女儿叫李梅，是个老师。",
            "我儿子叫李强，在银行上班。",
            "那他在哪里上班？",
        ],
        "expect_any": ["银行", "李强"],
        "reject_any": ["老师", "李梅"],
    },
    {
        "category": "memory",
        "name": "纠正年龄覆盖旧事实",
        "turns": ["我今年70岁。", "不对，我今年72岁。", "我今年多大？"],
        "expect_any": ["72"],
        "reject_any": ["70"],
    },
    {
        "category": "memory",
        "name": "来访时间口语回指",
        "turns": ["我孙子明天下午三点来看我。", "那他几点来？"],
        "expect_any": ["三点", "下午三点"],
        "reject_any": ["不知道", "来看我"],
    },
    {
        "category": "memory",
        "name": "担忧记忆",
        "turns": ["我最担心夜里起床会摔倒。", "你记得我最担心什么吗？"],
        "expect_any": ["摔倒", "夜里起床"],
        "reject_any": ["最担心的是担心"],
    },
    {
        "category": "reasoning",
        "name": "行程回忆加干扰",
        "turns": ["后天我要去社区医院体检。", "今天外面挺热闹。", "那我后天要做什么？"],
        "expect_any": ["社区医院", "体检"],
        "reject_any": ["我要去"],
    },
    {
        "category": "reasoning",
        "name": "待服药物指代",
        "turns": ["我刚吃完降压药了。", "半小时后还要吃阿司匹林。", "那个药什么时候吃？"],
        "expect_any": ["阿司匹林", "半小时后"],
        "reject_any": ["降压药"],
    },
    {
        "category": "reasoning",
        "name": "因果推理",
        "turns": ["我今天没吃早饭。", "现在有点头晕。", "我为什么会不舒服？"],
        "expect_any": ["没吃早饭", "饿", "低血糖"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "顺序规划",
        "turns": ["我每天早上八点吃降压药。", "明天八点半我要去看医生。", "那我明天早上应该先做什么？"],
        "expect_any": ["先吃降压药", "先吃药"],
        "reject_any": ["先去看医生"],
    },
    {
        "category": "rag",
        "name": "联系人检索",
        "turns": ["我女儿电话是多少？"],
        "expect_any": ["13800000001", "李女士"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "用药提醒检索",
        "turns": ["我每天几点吃降压药？"],
        "expect_any": ["08:00", "早上8", "早上 8"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "血压记录检索",
        "turns": ["我最近血压记录是多少？"],
        "expect_any": ["136/84", "血压"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "头晕知识检索",
        "turns": ["我头晕了该怎么办？"],
        "expect_any": ["休息", "坐下", "医生", "家属"],
        "reject_any": ["完全没事"],
    },
    {
        "category": "fact",
        "name": "网络事实问答-孔子",
        "turns": ["孔子是谁？"],
        "expect_any": ["思想家", "教育家", "儒家"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "网络事实问答-北极",
        "turns": ["北极能住人吗？"],
        "expect_any": ["可以", "因纽特", "科研"],
        "reject_any": ["绝对不能"],
    },
    {
        "category": "fact",
        "name": "网络事实问答-最高山峰",
        "turns": ["世界上最高的山是什么？"],
        "expect_any": ["珠穆朗玛", "珠峰"],
        "reject_any": ["黄山"],
    },
    {
        "category": "smalltalk",
        "name": "失落安慰",
        "turns": ["我老伴去世了。"],
        "expect_any": ["难过", "陪", "说说", "心里"],
        "reject_any": ["不知道", "无法参与人类情感"],
    },
    {
        "category": "smalltalk",
        "name": "心情安抚",
        "turns": ["我今天心情不好。"],
        "expect_any": ["难受", "陪", "说说", "先别憋着", "难过", "聊聊"],
        "reject_any": ["好的爷爷", "记录您的状态"],
    },
    {
        "category": "tool",
        "name": "家居控制指令",
        "turns": ["帮我把客厅灯打开。"],
        "expect_any": ["客厅灯", "打开"],
        "reject_any": ["不知道"],
    },
]


def _json_request(method: str, url: str, payload: dict | None = None) -> dict | list:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url=url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=180) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _list_messages(session_id: int) -> list[dict]:
    data = _json_request("GET", f"{JAVA_BASE}/api/sessions/{session_id}/messages")
    return data if isinstance(data, list) else []


def _last_message_id(session_id: int) -> int:
    messages = _list_messages(session_id)
    if not messages:
        return 0
    return int(messages[-1].get("id") or 0)


def _wait_for_assistant_message(session_id: int, baseline_last_id: int, timeout_s: float = 90.0) -> dict:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        messages = _list_messages(session_id)
        for message in reversed(messages):
            mid = int(message.get("id") or 0)
            if mid <= baseline_last_id:
                break
            if str(message.get("role")) == "assistant" and str(message.get("content") or "").strip():
                return message
        time.sleep(0.25)
    raise TimeoutError(f"timed out waiting for assistant message in session {session_id}")


def _send_runtime_text(text: str, session_id: int) -> dict:
    started_at = time.time()
    baseline_last_id = _last_message_id(session_id)
    _json_request("POST", f"{PYTHON_BASE}/v1/runtime/speech-text", {"text": text, "session_id": session_id})
    assistant = _wait_for_assistant_message(session_id, baseline_last_id)
    return {
        "user_input": text,
        "response": str(assistant.get("content") or ""),
        "elapsed_ms": round((time.time() - started_at) * 1000),
    }


def _contains_any(text: str, keywords: list[str]) -> bool:
    normalized = str(text or "").replace(" ", "")
    return any(keyword.replace(" ", "") in normalized for keyword in keywords)


def _hit_reject(text: str, keywords: list[str]) -> bool:
    normalized = str(text or "").replace(" ", "")
    return any(keyword.replace(" ", "") in normalized for keyword in keywords)


def main() -> int:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    log_dir = PROJECT_ROOT / "var" / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = log_dir / f"context_all_round_eval_20_{stamp}.jsonl"
    md_path = log_dir / f"context_all_round_eval_20_{stamp}.md"

    _json_request("GET", f"{PYTHON_BASE}/health")
    _json_request("GET", f"{JAVA_BASE}/actuator/health")

    bridge = JavaToolBridge(JavaBridgeConfig(base_url=JAVA_BASE, user_id=1))
    bridge.health()

    rows = []
    category_stats: dict[str, dict[str, int]] = {}
    total_elapsed = 0
    total_turns = 0
    pass_count = 0

    for index, case in enumerate(CASES, start=1):
        bridge.config.session_id = None
        session_id = int(bridge.ensure_session() or 0)
        if not session_id:
            raise RuntimeError("failed to create session")

        started_at = time.time()
        responses = []
        for turn in case["turns"]:
            result = _send_runtime_text(turn, session_id)
            responses.append(result)

        final_response = responses[-1]["response"] if responses else ""
        passed_expect = _contains_any(final_response, case["expect_any"])
        hit_reject = _hit_reject(final_response, case.get("reject_any", []))
        verdict = "pass" if passed_expect and not hit_reject else "fail"
        case_elapsed = round((time.time() - started_at) * 1000)
        avg_turn_ms = round(case_elapsed / max(1, len(case["turns"])))

        row = {
            "index": index,
            "category": case["category"],
            "name": case["name"],
            "turns": case["turns"],
            "responses": responses,
            "final_response": final_response,
            "expect_any": case["expect_any"],
            "reject_any": case.get("reject_any", []),
            "elapsed_ms": case_elapsed,
            "avg_turn_ms": avg_turn_ms,
            "response_chars": len(final_response),
            "verdict": verdict,
        }
        rows.append(row)
        total_elapsed += case_elapsed
        total_turns += len(case["turns"])
        pass_count += int(verdict == "pass")

        bucket = category_stats.setdefault(case["category"], {"pass": 0, "fail": 0})
        bucket[verdict] += 1
        print(
            f"[eval {index:02d}/{len(CASES)}] {case['category']} {case['name']} {verdict} "
            f"{case_elapsed}ms -> {final_response[:120]}"
        )

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    avg_case_ms = round(total_elapsed / max(1, len(rows)))
    avg_turn_ms = round(total_elapsed / max(1, total_turns))

    lines = [
        f"# 20 题全方面复杂上下文评测  {pass_count}/{len(rows)}",
        "",
        f"- JSONL: `{jsonl_path}`",
        f"- 平均单题耗时: `{avg_case_ms} ms`",
        f"- 平均单轮耗时: `{avg_turn_ms} ms`",
        f"- 分类统计: `{json.dumps(category_stats, ensure_ascii=False)}`",
        "",
        "## 明细",
    ]
    for row in rows:
        lines.append(
            f"- {row['index']}. [{row['category']}] {row['name']} `{row['verdict']}` "
            f"`{row['elapsed_ms']} ms` -> {row['final_response']}"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"markdown report: {md_path}")
    print(f"jsonl report: {jsonl_path}")
    print(f"score: {pass_count}/{len(rows)}")
    print(f"avg_case_ms: {avg_case_ms}")
    print(f"avg_turn_ms: {avg_turn_ms}")
    return 0 if pass_count == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(main())
