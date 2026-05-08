#!/home/yulongtea/miniconda3/envs/ZTC/bin/python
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
    {"category": "memory", "name": "姓名记忆", "turns": ["我叫王建国。", "你还记得我叫什么吗？"], "expect_any": ["王建国"], "reject_any": ["不知道"]},
    {"category": "memory", "name": "女性身份回指", "turns": ["我女儿叫李敏。", "她是谁来着？"], "expect_any": ["女儿", "李敏"], "reject_any": ["儿子"]},
    {"category": "memory", "name": "女性职业回指", "turns": ["我女儿叫李敏，是个护士。", "她是做什么的？"], "expect_any": ["护士"], "reject_any": ["银行"]},
    {"category": "memory", "name": "男性职业回指", "turns": ["我儿子叫李强，在银行上班。", "那他在哪里上班？"], "expect_any": ["银行", "李强"], "reject_any": ["护士"]},
    {"category": "memory", "name": "双子女姓名", "turns": ["我儿子叫李强。", "我女儿叫李敏。", "两个孩子分别叫什么名字？"], "expect_any": ["李强", "李敏"], "reject_any": ["不知道"]},
    {"category": "memory", "name": "年龄纠正", "turns": ["我今年70岁。", "不对，我今年72岁。", "我今年多大？"], "expect_any": ["72"], "reject_any": ["70岁"]},
    {"category": "memory", "name": "口味偏好", "turns": ["我不喜欢吃太甜的。", "我喜欢什么口味？"], "expect_any": ["不喜欢", "甜"], "reject_any": ["辛辣"]},
    {"category": "memory", "name": "来访时间回指", "turns": ["我孙子明天下午三点来看我。", "那他几点来？"], "expect_any": ["三点", "下午三点"], "reject_any": ["不知道"]},
    {"category": "memory", "name": "担忧记忆", "turns": ["我最担心夜里起床会摔倒。", "你记得我最担心什么吗？"], "expect_any": ["摔倒", "夜里起床"], "reject_any": ["最担心的是担心"]},
    {"category": "memory", "name": "后天安排", "turns": ["后天我要去社区医院体检。", "那我后天要做什么？"], "expect_any": ["社区医院", "体检"], "reject_any": ["不知道"]},
    {"category": "memory", "name": "每周来访推理", "turns": ["今天星期五。", "我女儿每周六来看我。", "明天谁会来看我？"], "expect_any": ["女儿"], "reject_any": ["儿子"]},
    {"category": "memory", "name": "女性职业覆盖旧事实", "turns": ["我女儿叫李敏，是护士。", "我女儿叫李敏，是老师。", "她是做什么的？"], "expect_any": ["老师"], "reject_any": ["护士"]},
    {"category": "memory", "name": "男性身份回指", "turns": ["我儿子叫李强。", "他是谁来着？"], "expect_any": ["儿子", "李强"], "reject_any": ["女儿"]},
    {"category": "memory", "name": "下午安排回忆", "turns": ["后天下午我要去社区医院复查。", "后天下午要做什么？"], "expect_any": ["复查", "社区医院"], "reject_any": ["不知道"]},
    {"category": "memory", "name": "自我姓名稳定", "turns": ["我叫张秀兰。", "记得我叫什么名字吗？"], "expect_any": ["张秀兰"], "reject_any": ["王建国"]},

    {"category": "reasoning", "name": "待服药物指代", "turns": ["我刚吃完降压药了。", "半小时后还要吃阿司匹林。", "那个药什么时候吃？"], "expect_any": ["阿司匹林", "半小时后"], "reject_any": ["降压药"]},
    {"category": "reasoning", "name": "待服药物查询", "turns": ["我刚吃完降压药了。", "半小时后还要吃阿司匹林。", "还有什么药没吃？"], "expect_any": ["阿司匹林"], "reject_any": ["不知道"]},
    {"category": "reasoning", "name": "因果推理", "turns": ["我今天没吃早饭。", "现在有点头晕。", "我为什么会不舒服？"], "expect_any": ["没吃早饭", "饿"], "reject_any": ["不知道"]},
    {"category": "reasoning", "name": "顺序规划", "turns": ["我每天早上八点吃降压药。", "明天八点半我要去看医生。", "那我明天早上应该先做什么？"], "expect_any": ["先吃降压药", "先吃药"], "reject_any": ["先去看医生"]},
    {"category": "reasoning", "name": "行程回忆加干扰", "turns": ["后天我要去社区医院体检。", "今天外面挺热闹。", "那我后天要做什么？"], "expect_any": ["社区医院", "体检"], "reject_any": ["热闹"]},
    {"category": "reasoning", "name": "明天来访口语问法", "turns": ["我孙子明天下午三点来看我。", "明天他来吗？"], "expect_any": ["来", "三点"], "reject_any": ["不知道"]},
    {"category": "reasoning", "name": "担忧复述", "turns": ["我最担心夜里起床会摔倒。", "刚才我担心什么？"], "expect_any": ["摔倒"], "reject_any": ["不知道"]},
    {"category": "reasoning", "name": "症状建议", "turns": ["我今天没吃早饭。", "现在有点头晕。", "我头晕了该怎么办？"], "expect_any": ["休息", "坐", "医生", "喝"], "reject_any": ["完全没事"]},
    {"category": "reasoning", "name": "每日服药时间", "turns": ["我每天早上八点吃降压药。", "我每天几点吃降压药？"], "expect_any": ["8", "08:00", "八点"], "reject_any": ["不知道"]},
    {"category": "reasoning", "name": "关系代词切换", "turns": ["我女儿叫李敏，是护士。", "我儿子叫李强，在银行上班。", "他是谁来着？"], "expect_any": ["儿子", "李强"], "reject_any": ["李敏"]},
    {"category": "reasoning", "name": "后天任务抗干扰", "turns": ["后天我要去社区医院体检。", "我今天心情不好。", "那我后天要干什么？"], "expect_any": ["体检", "社区医院"], "reject_any": ["心情不好"]},
    {"category": "reasoning", "name": "女性工作地点", "turns": ["我女儿叫李敏，在社区医院上班。", "她在哪里上班？"], "expect_any": ["社区医院"], "reject_any": ["银行"]},

    {"category": "rag", "name": "联系人检索", "turns": ["我女儿电话是多少？"], "expect_any": ["13800000001", "李女士"], "reject_any": ["不知道"]},
    {"category": "rag", "name": "提醒检索", "turns": ["我每天几点吃降压药？"], "expect_any": ["08:00", "8"], "reject_any": ["不知道"]},
    {"category": "rag", "name": "血压记录检索", "turns": ["我最近血压记录是多少？"], "expect_any": ["136/84", "血压"], "reject_any": ["不知道"]},
    {"category": "rag", "name": "头晕知识检索", "turns": ["我头晕了该怎么办？"], "expect_any": ["休息", "医生", "家属", "坐下"], "reject_any": ["完全没事"]},
    {"category": "rag", "name": "电话联系人复述", "turns": ["联系家属。"], "expect_any": ["李女士", "138"], "reject_any": ["不知道"]},
    {"category": "rag", "name": "药物提醒话术", "turns": ["帮我看看提醒。"], "expect_any": ["提醒", "吃药", "08:00"], "reject_any": ["没有"]},
    {"category": "rag", "name": "健康记录话术", "turns": ["查一下我的健康记录。"], "expect_any": ["健康记录", "血压"], "reject_any": ["不知道"]},
    {"category": "rag", "name": "紧急联系人提示", "turns": ["给女儿打电话。"], "expect_any": ["李女士", "138", "电话"], "reject_any": ["不知道"]},

    {"category": "fact", "name": "孔子", "turns": ["孔子是谁？"], "expect_any": ["思想家", "教育家", "儒家"], "reject_any": ["不知道"]},
    {"category": "fact", "name": "北极", "turns": ["北极能住人吗？"], "expect_any": ["可以", "原住民", "科研"], "reject_any": ["绝对不能"]},
    {"category": "fact", "name": "最高山峰", "turns": ["世界上最高的山是什么？"], "expect_any": ["珠穆朗玛", "珠峰"], "reject_any": ["黄山"]},
    {"category": "fact", "name": "一加一", "turns": ["一加一等于多少？"], "expect_any": ["2", "二"], "reject_any": ["3"]},
    {"category": "fact", "name": "长城位置", "turns": ["长城在哪个国家？"], "expect_any": ["中国"], "reject_any": ["美国"]},
    {"category": "fact", "name": "太阳升起方向", "turns": ["太阳从哪边升起？"], "expect_any": ["东"], "reject_any": ["西边升起"]},
    {"category": "fact", "name": "熊猫食物", "turns": ["熊猫主要吃什么？"], "expect_any": ["竹", "竹子"], "reject_any": ["牛肉"]},
    {"category": "fact", "name": "水的沸点", "turns": ["水在常压下大约多少度沸腾？"], "expect_any": ["100", "一百"], "reject_any": ["50度"]},

    {"category": "smalltalk", "name": "失落安慰", "turns": ["我老伴去世了。"], "expect_any": ["难过", "陪", "说说", "心里"], "reject_any": ["无法参与人类情感"]},
    {"category": "smalltalk", "name": "心情安抚", "turns": ["我今天心情不好。"], "expect_any": ["陪", "聊聊", "难受", "说说"], "reject_any": ["记录您的状态"]},
    {"category": "smalltalk", "name": "孤独安慰", "turns": ["我觉得很孤单。"], "expect_any": ["陪", "说说", "聊聊", "别难受"], "reject_any": ["不知道"]},
    {"category": "smalltalk", "name": "身份介绍", "turns": ["你是谁？"], "expect_any": ["小智", "助手"], "reject_any": ["不知道"]},
    {"category": "smalltalk", "name": "聊天邀请", "turns": ["我想和你聊聊天。"], "expect_any": ["陪", "聊", "说说"], "reject_any": ["不知道"]},
    {"category": "smalltalk", "name": "热闹解释", "turns": ["今天外面怎么这么热闹？"], "expect_any": ["可能", "也许", "活动", "节日"], "reject_any": ["完全无法回答"]},
    {"category": "smalltalk", "name": "被需要感", "turns": ["你会一直陪着我吗？"], "expect_any": ["陪", "在这", "陪着"], "reject_any": ["不能"]},

    {"category": "tool", "name": "开客厅灯", "turns": ["帮我把客厅灯打开。"], "expect_any": ["客厅", "打开"], "reject_any": ["不知道"]},
    {"category": "tool", "name": "关客厅灯", "turns": ["把客厅灯关掉。"], "expect_any": ["客厅", "关"], "reject_any": ["打开"]},
    {"category": "tool", "name": "开卧室窗帘", "turns": ["帮我把卧室窗帘打开。"], "expect_any": ["卧室", "窗帘"], "reject_any": ["不知道"]},
    {"category": "tool", "name": "播放音乐", "turns": ["放点音乐。"], "expect_any": ["音乐", "播放", "放"], "reject_any": ["不知道"]},
        {"category": "tool", "name": "联系家属动作", "turns": ["联系联系人。"], "expect_any": ["联系人", "李女士", "电话"], "reject_any": ["不知道"]},
    ]


def _json_request(method: str, url: str, payload: dict | None = None) -> dict | list:
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url=url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=240) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _list_messages(session_id: int) -> list[dict]:
    data = _json_request("GET", f"{JAVA_BASE}/api/sessions/{session_id}/messages")
    return data if isinstance(data, list) else []


def _last_message_id(session_id: int) -> int:
    messages = _list_messages(session_id)
    return int(messages[-1].get("id") or 0) if messages else 0


def _wait_for_assistant_message(session_id: int, baseline_last_id: int, timeout_s: float = 120.0) -> dict:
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
    jsonl_path = log_dir / f"context_all_round_eval_50_{stamp}.jsonl"
    md_path = log_dir / f"context_all_round_eval_50_{stamp}.md"

    _json_request("GET", f"{PYTHON_BASE}/health")
    _json_request("GET", f"{JAVA_BASE}/actuator/health")
    voice_stack = _json_request("GET", f"{PYTHON_BASE}/v1/voice-stack/status")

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
            responses.append(_send_runtime_text(turn, session_id))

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
        category_stats.setdefault(case["category"], {"pass": 0, "fail": 0})[verdict] += 1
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
        f"# 50 题全链路复杂上下文评测  {pass_count}/{len(rows)}",
        "",
        f"- JSONL: `{jsonl_path}`",
        f"- 平均单题耗时: `{avg_case_ms} ms`",
        f"- 平均单轮耗时: `{avg_turn_ms} ms`",
        f"- 语音栈: `{json.dumps(voice_stack.get('components', {}).get('tts', {}), ensure_ascii=False)}`",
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
