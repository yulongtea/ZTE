#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass
class Case:
    text: str
    mode: str = "speech"


DEFAULT_CASES: List[Case] = [
    Case("一加一等于多少"),
    Case("一周有几天"),
    Case("一年有几个月"),
    Case("今天星期几"),
    Case("中国的首都是哪里"),
    Case("太阳从哪边升起"),
    Case("你是谁"),
    Case("你能做什么"),
    Case("我今天心情不太好"),
    Case("我昨晚没睡好"),
    Case("开一下"),
    Case("打开客厅灯"),
    Case("关客厅灯"),
    Case("提醒我晚上八点吃药"),
    Case("联系一下家属"),
    Case("帮我联系联系人"),
    Case("给女儿打电话"),
    Case("帮我给女儿打个电话"),
    Case("小智，打开客厅灯", mode="wake"),
    Case("小智，我要知道一加一等于多少", mode="wake"),
]


def _request_json(url: str, *, method: str = "GET", payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(request, timeout=10) as response:
        body = response.read().decode("utf-8")
    return json.loads(body)


def _latest_event_id(base_url: str) -> int:
    data = _request_json(f"{base_url}/v1/runtime/events/poll?since=0&limit=1")
    return int(data.get("latest") or 0)


def _inject(base_url: str, case: Case) -> None:
    endpoint = "/v1/runtime/wake-text" if case.mode == "wake" else "/v1/runtime/speech-text"
    _request_json(f"{base_url}{endpoint}", method="POST", payload={"text": case.text})


def _wait_summary(base_url: str, since: int, timeout_s: float, expected_text: str) -> Optional[Dict[str, Any]]:
    deadline = time.time() + timeout_s
    turn_id = None
    while time.time() < deadline:
        data = _request_json(f"{base_url}/v1/runtime/events/poll?since={since}&limit=120")
        for event in data.get("events", []):
            payload = event.get("payload") or {}
            payload_type = payload.get("type")
            body = payload.get("data") or {}
            if payload_type == "speech_final" and body.get("text") == expected_text:
                turn_id = body.get("turn_id")
            if payload_type == "turn_summary":
                if turn_id is None:
                    continue
                if body.get("turn_id") == turn_id:
                    return body
        time.sleep(0.25)
    return None


def run_case(base_url: str, case: Case, timeout_s: float) -> Dict[str, Any]:
    since = _latest_event_id(base_url)
    started = time.time()
    _inject(base_url, case)
    expected_text = case.text
    if case.mode == "wake":
        expected_text = case.text.replace("小智，", "", 1).replace("小智,", "", 1).replace("小智", "", 1).strip()
    summary = _wait_summary(base_url, since, timeout_s, expected_text)
    elapsed_ms = int((time.time() - started) * 1000)
    return {
        "text": case.text,
        "mode": case.mode,
        "ok": summary is not None,
        "elapsed_ms": elapsed_ms,
        "summary": summary,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run voice colloquial regression probes against the local runtime.")
    parser.add_argument("--base-url", default="http://127.0.0.1:8000", help="Python runtime base URL")
    parser.add_argument("--timeout", type=float, default=10.0, help="Timeout per case in seconds")
    parser.add_argument("--text", action="append", default=[], help="Run only the provided text(s)")
    args = parser.parse_args()

    cases = [Case(text=item) for item in args.text] if args.text else DEFAULT_CASES

    failures = 0
    for case in cases:
        try:
            result = run_case(args.base_url, case, args.timeout)
        except urllib.error.URLError as exc:
            print(f"[ERROR] {case.text}: {exc}", file=sys.stderr)
            return 2
        if not result["ok"]:
            failures += 1
            print(f"[TIMEOUT] {case.text}")
            continue
        summary = result["summary"] or {}
        print(
            json.dumps(
                {
                    "text": case.text,
                    "mode": case.mode,
                    "route": summary.get("route"),
                    "response": summary.get("final_response"),
                    "tool": summary.get("final_tool"),
                    "total_ms": summary.get("end_to_end_latency_ms"),
                    "tts_ms": summary.get("tts_latency_ms"),
                    "elapsed_ms": result["elapsed_ms"],
                },
                ensure_ascii=False,
            )
        )

    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
