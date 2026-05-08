import re
import uuid
import yaml
import time
from pathlib import Path
from langchain_deepseek import ChatDeepSeek
from langchain_community.llms import LlamaCpp
from langchain.tools import tool
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
import requests

# ==========================================
# 1. 加载云端大脑 (DeepSeek)
# ==========================================
print("☁️ 正在初始化云端大脑 (DeepSeek)...")
config_path = Path(__file__).resolve().parent.parent / "configs" / "llm_config.yaml"
# 注意：如果你的路径有变，请自行修改 config_path
try:
    with open(config_path, "r") as f:
        cfg = yaml.safe_load(f)["deepseek"]
    cloud_llm = ChatDeepSeek(
        api_key=cfg["api_key"],
        model=cfg["model"],
        temperature=cfg["temperature"],
        max_tokens=cfg["max_tokens"],
        top_p=cfg["top_p"],
    )
except Exception as e:
    print(f"警告：读取 DeepSeek 配置失败，请检查路径。错误: {e}")
    # 这里你可以直接写死 API_KEY 用于快速测试
    # cloud_llm = ChatDeepSeek(api_key="sk-xxxx", model="deepseek-chat")

# ==========================================
# 2. 加载本地小脑 (Qwen-1.7B)
# ==========================================
print("🛡️ 正在初始化本地小脑 (Qwen-1.7B)...")
local_brain = LlamaCpp(
    model_path="/home/yulongtea/zte_project/models/Qwen2.5-1.5B-Instruct-Q4_K_M.gguf",
    n_gpu_layers=-1,
    n_ctx=2048,
    temperature=0.3, 
    max_tokens=1024,
    verbose=False,
)

# ==========================================
# 3. 本地小脑系统提示词 (含防 API 崩溃指令)
# ==========================================
LOCAL_SYSTEM_PROMPT = """你是一个运行在设备本地的“隐私守门员与安抚助手”，扮演老人的孙女小美。
你的任务有三个：
1. 生成一句孙女语气的安抚话语。
2. 识别隐私实体（具体家庭住址、他人姓名）并用 <mask_1>、<mask_2> 替换。
3. 【极度重要】：绝对不要替换城市名称（如内江、北京）或常规名词，否则云端将无法查询天气！

严格按照以下格式输出：
安抚：[安抚话语]
<mask_1>：[隐私词1，无则留空]
脱敏需求：[替换后的原话]

--- 示例 ---
老人：住建国路的李阿姨说明天内江下雨，帮我查查内江天气。
安抚：好的爷爷，我马上帮您查内江的天气。
<mask_1>：建国路
<mask_2>：李阿姨
脱敏需求：住<mask_1>的<mask_2>说明天内江下雨，帮我查查内江天气。
"""

def extract_masks_and_prompt(raw_output: str):
    comfort_match = re.search(r"安抚：([^\n]+)", raw_output)
    comfort_text = comfort_match.group(1).strip() if comfort_match else "爷爷稍等，我帮您看看。"
    
    local_mask_dict = {}
    mask_matches = re.finditer(r"(<mask_\d+>)：([^\n]+)", raw_output)
    for match in mask_matches:
        mask_id = match.group(1).strip()
        mask_value = match.group(2).strip()
        if mask_value and mask_value not in ["无", "留空", ""]:
            local_mask_dict[mask_id] = mask_value
            
    clean_match = re.search(r"脱敏需求：([^\n]+)", raw_output)
    cleansed_prompt = clean_match.group(1).strip() if clean_match else raw_output
    
    return comfort_text, local_mask_dict, cleansed_prompt

# ==========================================
# 4. 定义 Java 天气工具 (你的原版代码)
# ==========================================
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

# ==========================================
# 5. 云端大脑 ReAct 执行器 (你的原版逻辑)
# ==========================================
def extract_final(text: str) -> str:
    if "Final Answer:" in text:
        text = text.split("Final Answer:", 1)[1]
    return text.strip()

CLOUD_SYSTEM_PROMPT = """你是天气助手，可以通过工具获取实时天气信息。可用工具：get_weather。
如果需要查询天气，必须按以下格式调用工具（不要加额外文字）：
Action: get_weather
Action Input: 城市名
Observation 收到后，直接根据返回结果回答用户。
注意：用户的提问中可能包含 <mask_1> 等代号，回复时请原样保留这些代号！
如果不需要工具，直接回答即可。"""

def cloud_brain_process(cleansed_prompt: str, max_steps: int = 3) -> str:
    messages = [SystemMessage(content=CLOUD_SYSTEM_PROMPT), HumanMessage(content=cleansed_prompt)]
    
    for step in range(max_steps):
        reply = cloud_llm.invoke(messages)
        raw = reply.content
        print(f"   [云端 ReAct 步骤 {step+1}] 输出: {raw.strip()}")

        if "Action:" not in raw:
            return extract_final(raw)

        action = re.search(r"Action:\s*([^\n]+)", raw)
        arg = re.search(r"Action Input:\s*([^\n]+)", raw)

        if not action:
            return extract_final(raw)

        tool_name = action.group(1).strip()
        tool_input = arg.group(1).strip() if arg else ""

        print(f"   [云端触发 Java 工具]: {tool_name}({tool_input})")

        if tool_name in tool_map:
            observation = tool_map[tool_name].invoke(tool_input)
            clean_obs = observation.replace('\n', ' ')
            print(f"   [Java 工具返回]: {clean_obs}")
        else:
            observation = "未知工具"

        messages.append(AIMessage(content=raw))
        messages.append(HumanMessage(content=f"Observation: {observation}"))

    messages.append(HumanMessage(content="请用中文直接给出最终回答。"))
    return extract_final(cloud_llm.invoke(messages).content)

# ==========================================
# 6. 主调度器：全链路串联
# ==========================================
def dual_brain_agent_run(user_input: str):
    print(f"\n{'='*70}")
    print(f"👴 老人原话: {user_input}")
    print(f"{'='*70}\n")
    
    # 阶段 1：本地小脑脱敏与安抚
    print("▶️ [阶段 1: 本地小脑处理]")
    local_msg = f"<|im_start|>system\n{LOCAL_SYSTEM_PROMPT}<|im_end|>\n<|im_start|>user\n{user_input}<|im_end|>\n<|im_start|>assistant\n"
    raw_local_output = local_brain.invoke(local_msg)
    
    comfort_text, mask_dict, cleansed_prompt = extract_masks_and_prompt(raw_local_output)
    
    print(f"📢 [瞬间触发 TTS 播报]: \"{comfort_text}\"  <-- (掩盖了网络延迟！)")
    print(f"🔐 [本地拦截隐私字典]: {mask_dict}")
    print(f"📤 [发往云端的安全文本]: {cleansed_prompt}\n")
    
    # 阶段 2：云端大模型复杂推理
    print("▶️ [阶段 2: 云端大脑 API 及 Java 接口调度]")
    cloud_response = cloud_brain_process(cleansed_prompt)
    print(f"\n📥 [云端最终原始返回]: {cloud_response}")
    
    # 阶段 3：本地回填
    print("\n▶️ [阶段 3: 本地内存隐私回填]")
    final_answer = cloud_response
    for mask_id, true_value in mask_dict.items():
        final_answer = final_answer.replace(mask_id, true_value)
        
    print(f"📢 [接力触发 TTS 播报]: \"{final_answer}\"\n")


if __name__ == "__main__":
    # 测试用例：既有天气意图，又有敏感隐私
    query = "小美啊，今天我去兴隆菜市场碰到的张麻子说明天西安有大雨，你帮我查查西安的天气到底怎么样。"
    dual_brain_agent_run(query)