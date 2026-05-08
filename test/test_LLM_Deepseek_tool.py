import re
import uuid
import yaml
from pathlib import Path
from langchain_deepseek import ChatDeepSeek
from langchain.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
import requests

# ---------- 1. 加载配置 ----------
config_path = Path(__file__).resolve().parent.parent / "configs" / "llm_config.yaml"
with open(config_path, "r") as f:
    cfg = yaml.safe_load(f)["deepseek"]

llm = ChatDeepSeek(
    api_key=cfg["api_key"],
    model=cfg["model"],
    temperature=cfg["temperature"],
    max_tokens=cfg["max_tokens"],
    top_p=cfg["top_p"],
)

# ---------- 2. 定义天气工具（调用本项目的 Java 工具接口） ----------
JAVA_TOOL_URL = "http://127.0.0.1:8081/api/agent/tools/execute"


@tool
def get_weather(city: str) -> str:
    """查询城市的实时天气。输入城市名（支持中文，如"西安"）"""
    payload = {
        "requestId": str(uuid.uuid4()),
        "userId": 1,
        "source": "langchain_agent",
        "tool": {
            "name": "query_weather",
            "args": {"city": city, "days": 1},
        },
    }
    try:
        resp = requests.post(JAVA_TOOL_URL, json=payload, timeout=15)
        resp.raise_for_status()
        body = resp.json()

        if body.get("status") == "succeeded" and body.get("result"):
            r = body["result"]
            fc = r.get("forecast", {})
            dates = fc.get("dates", [])
            t_max = fc.get("temperature_max_c", [])
            t_min = fc.get("temperature_min_c", [])
            precip = fc.get("precipitation_probability_pct", [])
            parts = [f"{city}（{r.get('country', '')}）"]
            for i, d in enumerate(dates):
                hi = t_max[i] if i < len(t_max) else "?"
                lo = t_min[i] if i < len(t_min) else "?"
                pp = precip[i] if i < len(precip) else "?"
                parts.append(f"{d}: {lo}°C ~ {hi}°C, 降水概率 {pp}%")
            return "\n".join(parts)

        err = body.get("error") or {}
        msg = err.get("errorMessage", "未知错误")
        return f"查询{city}天气失败: {msg}"
    except requests.ConnectionError:
        return "Java 服务未启动，请先运行 python main.py"
    except Exception as e:
        return f"查询{city}天气异常: {e}"


tools = [get_weather]
tool_map = {t.name: t for t in tools}

# ---------- 3. 系统提示 ----------
system_prompt = """你是天气助手，可以通过工具获取实时天气信息。可用工具：get_weather。
如果需要查询天气，必须按以下格式调用工具（不要加额外文字）：
Action: get_weather
Action Input: 城市名
Observation 收到后，直接根据返回结果回答用户。
如果不需要工具，直接回答即可。"""

# ---------- 4. 回答清洗函数 ----------
def extract_final(text: str) -> str:
    if "Final Answer:" in text:
        text = text.split("Final Answer:", 1)[1]
    return text.strip()

# ---------- 5. Agent 循环 ----------
def run_agent(user_input: str, max_steps: int = 3) -> str:
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_input)]

    for step in range(max_steps):
        print(f"\n{'='*60}")
        print(f"第 {step+1} 步：模型思考中...")
        reply = llm.invoke(messages)
        raw = reply.content
        print(f"模型输出:\n{raw}\n")

        if "Action:" not in raw:
            print("模型直接回答（无需工具）")
            return extract_final(raw)

        action = re.search(r"Action:\s*([^\n]+)", raw)
        arg = re.search(r"Action Input:\s*([^\n]+)", raw)

        if not action:
            return extract_final(raw)

        tool_name = action.group(1).strip()
        tool_input = arg.group(1).strip() if arg else ""

        print(f"调用工具: {tool_name}，参数: {tool_input}")

        if tool_name in tool_map:
            observation = tool_map[tool_name].invoke(tool_input)
            print(f"工具返回 (Observation):\n{observation}")
        else:
            print("未知工具，直接返回模型输出。")
            return extract_final(raw)

        messages.append(AIMessage(content=raw))
        messages.append(HumanMessage(content=f"Observation: {observation}"))

    print(f"\n已达到最大步数 {max_steps}，强制生成最终回答...")
    messages.append(HumanMessage(content="请用中文直接给出最终回答。"))
    final_raw = llm.invoke(messages).content
    return extract_final(final_raw)

# ---------- 6. 测试 ----------
if __name__ == "__main__":
    query = "内江今天天气怎么样？"
    final_answer = run_agent(query)
    print(f"\n{'='*60}")
    print(f"最终答案: {final_answer}")
