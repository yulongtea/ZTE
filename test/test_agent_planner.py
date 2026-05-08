from __future__ import annotations

from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "algorithm" / "python"))

from app.agent.planner import TaskPlanner
from app.agent.schemas import AgentRequest
from app.voice.types import IntentPrediction, RouteDecision


def test_weather_query_with_city_is_local_tool():
    request = AgentRequest(
        text="帮我查一下内江明天天气",
        intent=IntentPrediction(label_id=2, label_name="查询天气", confidence=0.95, scores={}),
        route=RouteDecision(needs_cloud=True, reason="weather"),
    )

    plan = TaskPlanner().plan(request)

    assert plan.mode == "local_tool"
    assert plan.tool_name == "query_weather"
    assert plan.tool_args["city"] == "内江"


def test_set_medication_routes_to_local_reminder_tool():
    request = AgentRequest(
        text="提醒我今晚八点吃降压药",
        intent=IntentPrediction(label_id=5, label_name="健康/设备管理", confidence=0.91, scores={}),
        route=RouteDecision(needs_cloud=False, reason="rule"),
        fine_intent="set_medication",
        slots={"task": "吃降压药", "reminderTime": "20:00"},
    )

    plan = TaskPlanner().plan(request)

    assert plan.mode == "local_tool"
    assert plan.tool_name == "set_reminder"
    assert plan.tool_args["task"] == "吃降压药"
    assert plan.tool_args["reminderTime"] == "20:00"


def test_emergency_call_routes_to_phone_tool():
    request = AgentRequest(
        text="帮我给女儿打个电话",
        intent=IntentPrediction(label_id=8, label_name="紧急求助", confidence=0.94, scores={}),
        route=RouteDecision(needs_cloud=False, reason="rule"),
        fine_intent="emergency_call",
        slots={},
    )

    plan = TaskPlanner().plan(request)

    assert plan.mode == "local_tool"
    assert plan.tool_name == "phone_call"
    assert plan.tool_args["relationship"] == "daughter"
