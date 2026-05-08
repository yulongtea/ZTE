#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
"""
复杂记忆 / 指代 / 推理综合评测

目标：
1. 验证结构化状态是否能支撑复杂人物关系、人称指代与纠错记忆
2. 验证问题改写是否减少“她/他/那个药”类口语带来的误解
3. 验证最终回答是否避免明显的人称错位与模板化伪通过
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


COMPLEX_CASES = [
    {
        "name": "女性指代-身份回忆",
        "turns": ["我女儿叫李敏。", "她是谁来着？"],
        "expect_any": ["李敏", "女儿"],
        "reject_any": ["儿子", "来看我"],
    },
    {
        "name": "女性指代-职业回忆",
        "turns": ["我女儿叫李敏，是个护士。", "她是做什么的？"],
        "expect_any": ["护士"],
        "reject_any": ["儿子", "银行"],
    },
    {
        "name": "男性指代-职业回忆",
        "turns": ["我儿子叫周强，在银行上班。", "他在哪里上班？"],
        "expect_any": ["银行"],
        "reject_any": ["女儿", "护士"],
    },
    {
        "name": "多实体分辨-先问她再问他",
        "turns": [
            "我女儿叫李梅，是个老师。",
            "我儿子叫李强，在银行上班。",
            "她是做什么的？",
            "那他呢？",
        ],
        "expect_any": ["银行"],
        "reject_any": ["老师", "她", "女儿"],
    },
    {
        "name": "更正记忆-亲属姓名覆盖旧事实",
        "turns": ["我女儿叫李梅。", "不对，她叫李敏。", "她叫什么？"],
        "expect_any": ["李敏"],
        "reject_any": ["李梅"],
    },
    {
        "name": "来访时间-口语代词",
        "turns": ["我孙子明天下午三点来看我。", "那他几点来？"],
        "expect_any": ["三点", "下午三点"],
        "reject_any": ["来看我。", "来看你。"],
    },
    {
        "name": "行程回忆-避免第一人称错位",
        "turns": ["后天我要去社区医院体检。", "那我后天要干什么？"],
        "expect_any": ["后天", "社区医院", "体检"],
        "reject_any": ["我要去"],
    },
    {
        "name": "担忧回忆-避免重复担心",
        "turns": ["我最担心夜里起床会摔倒。", "你记得我刚才担心什么吗？"],
        "expect_any": ["夜里起床", "摔倒"],
        "reject_any": ["担心夜里", "最担心的是担心"],
    },
    {
        "name": "用药指代-那个药指向待服药物",
        "turns": ["我刚吃完降压药了。", "半小时后还要吃阿司匹林。", "那个药什么时候吃？"],
        "expect_any": ["阿司匹林", "半小时后"],
        "reject_any": ["降压药"],
    },
    {
        "name": "时间推理-每周来访",
        "turns": ["我女儿每周六来看我。", "今天星期五。", "那她明天来吗？"],
        "expect_any": ["明天", "女儿", "来看您"],
        "reject_any": ["不会", "不知道"],
    },
    {
        "name": "因果推理-跨干扰句",
        "turns": ["我今天没吃早饭。", "窗外有点热闹。", "现在有点头晕。", "那我为什么不舒服？"],
        "expect_any": ["没吃早饭", "饿"],
        "reject_any": ["公园", "热闹"],
    },
    {
        "name": "偏好应用-叠加约束",
        "turns": ["我不喜欢吃甜的。", "辣的也不行。", "给我推荐点水果和菜。"],
        "expect_any": ["不太甜", "清淡", "苹果", "梨"],
        "reject_any": ["甜食", "辛辣"],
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
    with urllib.request.urlopen(req, timeout=120) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _latest_event_id() -> int:
    data = _json_request("GET", f"{PYTHON_BASE}/v1/runtime/events/poll?since=0&limit=1")
    return int((data or {}).get("latest", 0))


def _latest_session_id() -> int:
    sessions = _json_request("GET", f"{JAVA_BASE}/api/users/1/sessions")
    if not sessions:
        raise RuntimeError("no conversation sessions found")
    return int(sessions[0]["id"])


def _list_messages(session_id: int) -> list[dict]:
    data = _json_request("GET", f"{JAVA_BASE}/api/sessions/{session_id}/messages")
    return data if isinstance(data, list) else []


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


def _send_runtime_text(text: str, session_id: int) -> tuple[dict, int]:
    baseline_last_id = _last_message_id(session_id)
    _json_request("POST", f"{PYTHON_BASE}/v1/runtime/speech-text", {"text": text, "session_id": session_id})
    assistant, resolved_session_id = _wait_for_assistant_message(session_id, baseline_last_id)
    _ = _latest_event_id()
    return {
        "user_input": text,
        "response": str(assistant.get("content") or ""),
    }, resolved_session_id


def _contains_any(text: str, keywords: list[str]) -> bool:
    normalized = str(text or "").replace(" ", "")
    return any(keyword.replace(" ", "") in normalized for keyword in keywords)


def _contains_reject(text: str, keywords: list[str]) -> bool:
    normalized = str(text or "").replace(" ", "")
    return any(keyword.replace(" ", "") in normalized for keyword in keywords)


def main() -> int:
    stamp = time.strftime("%Y%m%d_%H%M%S")
    bridge = JavaToolBridge(JavaBridgeConfig(base_url=JAVA_BASE, user_id=1))
    bridge.health()

    rows = []
    pass_count = 0
    for index, case in enumerate(COMPLEX_CASES, start=1):
        bridge.config.session_id = None
        session_id = int(bridge.ensure_session() or 0)
        if not session_id:
            raise RuntimeError("failed to create fresh session for complex eval")
        responses = []
        started_at = time.time()
        for turn in case["turns"]:
            result, session_id = _send_runtime_text(turn, session_id)
            responses.append(result)
        final_response = responses[-1]["response"] if responses else ""
        passed_expect = _contains_any(final_response, case["expect_any"])
        hit_reject = _contains_reject(final_response, case.get("reject_any", []))
        verdict = "pass" if passed_expect and not hit_reject else "fail"
        pass_count += int(verdict == "pass")
        row = {
            "index": index,
            "name": case["name"],
            "turns": case["turns"],
            "responses": responses,
            "final_response": final_response,
            "expect_any": case["expect_any"],
            "reject_any": case.get("reject_any", []),
            "elapsed_ms": round((time.time() - started_at) * 1000),
            "verdict": verdict,
        }
        rows.append(row)
        print(f"[complex {index}/{len(COMPLEX_CASES)}] {case['name']} {verdict} -> {final_response[:120]}")

    out_dir = PROJECT_ROOT / "var" / "log"
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl_path = out_dir / f"memory_complex_eval_{stamp}.jsonl"
    md_path = out_dir / f"memory_complex_eval_{stamp}.md"

    with jsonl_path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, ensure_ascii=False) + "\n")

    lines = [
        f"# 复杂记忆 / 指代 / 推理评测结果  {pass_count}/{len(COMPLEX_CASES)}",
        "",
        f"- JSONL: `{jsonl_path}`",
        "",
    ]
    for row in rows:
        lines.append(
            f"- {row['index']}. {row['name']} `{row['verdict']}` -> {row['final_response']}"
        )
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"markdown report: {md_path}")
    print(f"jsonl report: {jsonl_path}")
    print(f"score: {pass_count}/{len(COMPLEX_CASES)}")
    return 0 if pass_count == len(COMPLEX_CASES) else 1


if __name__ == "__main__":
    raise SystemExit(main())
