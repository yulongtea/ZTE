import re
import uuid
from langchain_community.llms import LlamaCpp
from langchain.tools import tool
import requests

# ---------- 1. 加载本地模型 ----------
llm = LlamaCpp(
    model_path="/home/yulongtea/zte_project/models/Qwen2.5-1.5B-Instruct-Q4_K_M.gguf",
    n_gpu_layers=-1,
    n_ctx=2048,
    temperature=0.1, # 进一步调低温度，严禁其发散思维
    max_tokens=1024,
    stop=["Observation:", "Observation", "观察："], # 【极度关键】：强行堵住它的嘴
    verbose=False,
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
system_prompt = """你是一个智能助手，可以通过工具获取实时信息。可用工具：get_weather。

【严格规范】
1. 当你需要查询天气时，必须且只能按照以下格式：
Thought: 我需要查询天气工具来回答用户。
Action: get_weather
Action Input: 城市名

2. 当你收到 Observation（观察结果）后，或者你不需要工具就能回答时，绝对不允许再使用 Action！必须按照以下格式直接回答：
Thought: 我已经有足够的信息来回答用户了。
Final Answer: [用中文直接写出你的最终回答，注意语气要像关心老人的孙女一样]

--- 示例 ---
用户：北京今天天气怎么样？
Thought: 我需要调用 get_weather 工具查北京天气。
Action: get_weather
Action Input: 北京
Observation: 北京今天晴，20度
Thought: 我已经拿到数据，可以直接回答了。
Final Answer: 爷爷，北京今天是晴天，20度哦，出门记得穿件外套。
--- 示例结束 ---
"""

# ---------- 4. 回答清洗函数 ----------
def extract_final(text: str) -> str:
    """从模型输出中提取最终回答"""
    if "Final Answer:" in text:
        text = text.split("Final Answer:", 1)[1]
    for tag in ["<|im_end|>", "（注："]:
        if tag in text:
            text = text.split(tag)[0]
    return text.strip()

# ---------- 5. 手工 Agent 循环（带过程打印）----------
def run_agent(user_input: str, max_steps: int = 3) -> str:
    messages = (
        f"<|im_start|>system\n{system_prompt}<|im_end|>\n"
        f"<|im_start|>user\n{user_input}<|im_end|>\n"
        f"<|im_start|>assistant\n"
    )

    for step in range(max_steps):
        print(f"\n{'='*60}")
        print(f"第 {step+1} 步：模型思考中...")
        raw = llm.invoke(messages)
        print(f"模型输出:\n{raw}\n")

        if "Action:" not in raw:
            final = extract_final(raw)
            print("模型直接回答（无需工具）")
            return final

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

        messages += raw + f"\nObservation: {observation}\n"

    print(f"\n已达到最大步数 {max_steps}，强制生成最终回答...")
    final_raw = llm.invoke(messages + "\n请用中文直接给出最终回答：")
    return extract_final(final_raw)

# ---------- 6. 测试 ----------
if __name__ == "__main__":
    query = "我想知道北京天气？"
    final_answer = run_agent(query)
    print(f"\n{'='*60}")
    print(f"最终答案: {final_answer}")
