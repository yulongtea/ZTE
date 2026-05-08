"""
隐私脱敏对比测试: model.onnx (FP32) vs model_quantized.onnx (INT8) vs Jieba HMM
三层架构: 正则规则 → ONNX NER → DeepSeek LLM 兜底
额外对比: Jieba HMM 独立脱敏
"""

import re
import json
import time
import yaml
import numpy as np
import onnxruntime as ort
import jieba.posseg as pseg
from transformers import AutoTokenizer
from pathlib import Path
from langchain_deepseek import ChatDeepSeek
from langchain_core.messages import SystemMessage, HumanMessage

BASE_DIR = Path(__file__).resolve().parent.parent / "models"
MODEL_DIR = BASE_DIR / "privacy-ner-onnx"
CONFIG_PATH = Path(__file__).resolve().parent.parent / "configs" / "llm_config.yaml"

PRIVACY_LABELS = {"name", "address", "mobile", "email", "QQ", "vx"}
CITY_BLACKLIST = {
    "西安", "北京", "上海", "广州", "深圳", "成都", "武汉", "杭州", "南京",
    "重庆", "天津", "苏州", "长沙", "郑州", "东莞", "青岛", "沈阳", "宁波",
    "昆明", "大连", "厦门", "福州", "无锡", "合肥", "济南", "佛山", "南通",
    "哈尔滨", "石家庄", "太原", "兰州", "贵阳", "海口", "西宁", "拉萨",
    "南宁", "银川", "乌鲁木齐", "呼和浩特", "温州", "常州", "徐州", "烟台",
    "内江", "珠海", "中山", "惠州", "泉州","北京",
}

# ==========================================
# 第 1 层: 正则规则
# ==========================================
REGEX_RULES = [
    ("id_card", re.compile(r"(?<!\d)[1-9]\d{5}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])\d{3}[\dXx](?!\d)")),
    ("mobile", re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")),
    ("email", re.compile(r"[a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}")),
    ("name_title", re.compile(r"[一-鿿]{1,3}(?:阿姨|大爷|大叔|大妈|叔叔|奶奶|爷爷|医生|老师|师傅|教授|警官|先生|女士|小姐|兄弟|妹子|哥|姐|哥|嫂|弟|妹)(?=[一-鿿说去在到被把让给叫请跟和与了着的,，。！？\s]|$)")),
    ("name_generic", re.compile(r"(?:我叫|我是|他叫|他是|她叫|她是|名叫|姓名是|这是)[一-鿿]{2,3}")),
]


def regex_extract(text: str) -> list[dict]:
    results = []
    occupied = set()
    for label, pattern in REGEX_RULES:
        for m in pattern.finditer(text):
            if label == "name_generic":
                # 跳过前缀词，只保留人名部分
                prefix_len = len(m.group()) - len(re.sub(r"^(?:我叫|我是|他叫|他是|她叫|她是|名叫|姓名是|这是)", "", m.group()))
                ent = m.group()[prefix_len:]
                start = m.start() + prefix_len
                end = m.end()
            else:
                ent = m.group()
                start = m.start()
                end = m.end()
            span = set(range(start, end))
            if occupied & span:
                continue
            results.append({"entity": ent, "type": label, "start": start, "end": end})
            occupied |= span
    results.sort(key=lambda x: x["start"])
    return results


# ==========================================
# 第 2 层: ONNX NER
# ==========================================
class ONNXNERModel:
    def __init__(self, onnx_path: str, tokenizer_path: str, config_path: str):
        self.session = ort.InferenceSession(onnx_path, providers=["CPUExecutionProvider"])
        self.tokenizer = AutoTokenizer.from_pretrained(tokenizer_path)
        with open(config_path, "r") as f:
            cfg = json.load(f)
        self.id2label = {int(k): v for k, v in cfg["id2label"].items()}

    def predict(self, text: str) -> list[dict]:
        inputs = self.tokenizer(text, return_tensors="np", padding=True, truncation=True, max_length=512)
        input_feed = {
            "input_ids": inputs["input_ids"].astype(np.int64),
            "attention_mask": inputs["attention_mask"].astype(np.int64),
            "token_type_ids": inputs.get("token_type_ids", np.zeros_like(inputs["input_ids"])).astype(np.int64),
        }
        logits = self.session.run(None, input_feed)[0][0]
        pred_ids = np.argmax(logits, axis=-1)
        tokens = self.tokenizer.convert_ids_to_tokens(inputs["input_ids"][0])
        raw = []
        for i, (tok, pred) in enumerate(zip(tokens, pred_ids)):
            label = self.id2label[pred]
            if label != "O" and tok not in ("[CLS]", "[SEP]", "[PAD]"):
                raw.append({"entity": tok, "label": label, "pos": i})
        return self._merge(raw)

    def _merge(self, entities: list[dict]) -> list[dict]:
        if not entities:
            return []
        merged = []
        cur_text = entities[0]["entity"]
        cur_label = entities[0]["label"]
        cur_type = cur_label.split("-", 1)[-1]
        cur_start = entities[0]["pos"]
        cur_end = entities[0]["pos"]
        for e in entities[1:]:
            etype = e["label"].split("-", 1)[-1]
            if e["label"].startswith("I-") and etype == cur_type and e["pos"] == cur_end + 1:
                cur_text += e["entity"].replace("##", "")
                cur_end = e["pos"]
            else:
                if cur_type in PRIVACY_LABELS:
                    merged.append({"entity": cur_text, "type": cur_type})
                cur_text = e["entity"]
                cur_label = e["label"]
                cur_type = etype
                cur_start = e["pos"]
                cur_end = e["pos"]
        if cur_type in PRIVACY_LABELS:
            merged.append({"entity": cur_text, "type": cur_type})
        return merged


# ==========================================
# Jieba HMM 独立脱敏对比
# ==========================================
# nr=人名, ns=地名, nt=机构名
JIEBA_PRIVACY_FLAGS = {"nr", "ns", "nt"}


def jieba_extract(text: str) -> list[dict]:
    results = []
    for word, flag in pseg.cut(text, HMM=True):
        if flag not in JIEBA_PRIVACY_FLAGS:
            continue
        if word in CITY_BLACKLIST:
            continue
        if len(word) < 2:
            continue
        start = text.find(word)
        if start == -1:
            continue
        label = {"nr": "name", "ns": "address", "nt": "organization"}[flag]
        results.append({"entity": word, "type": label, "start": start, "end": start + len(word)})
    results.sort(key=lambda x: x["start"])
    return results


def jieba_mask(text: str, entities: list[dict]) -> tuple[str, dict]:
    mask_map = {}
    result = text
    offset = 0
    for i, e in enumerate(entities, 1):
        tag = f"<mask_{i}>"
        mask_map[tag] = {"entity": e["entity"], "type": e["type"]}
        start = e["start"] + offset
        end = start + len(e["entity"])
        result = result[:start] + tag + result[end:]
        offset += len(tag) - len(e["entity"])
    return result, mask_map


# ==========================================
# 合并去重
# ==========================================
def merge_entities(regex_ents: list[dict], ner_ents: list[dict], text: str) -> list[dict]:
    all_ents = list(regex_ents)
    occupied = set()
    for e in regex_ents:
        occupied.update(range(e["start"], e["end"]))

    for e in ner_ents:
        ent_text = e["entity"]
        # 跳过城市名
        if ent_text in CITY_BLACKLIST:
            continue
        start = text.find(ent_text)
        if start == -1:
            continue
        end = start + len(ent_text)
        if not occupied.intersection(range(start, end)):
            all_ents.append({"entity": ent_text, "type": e["type"], "start": start, "end": end})
            occupied.update(range(start, end))

    all_ents.sort(key=lambda x: x["start"])
    return all_ents


def mask_text(text: str, entities: list[dict]) -> tuple[str, dict]:
    mask_map = {}
    result = text
    offset = 0
    for i, e in enumerate(entities, 1):
        tag = f"<mask_{i}>"
        mask_map[tag] = {"entity": e["entity"], "type": e["type"]}
        start = e["start"] + offset
        end = start + len(e["entity"])
        result = result[:start] + tag + result[end:]
        offset += len(tag) - len(e["entity"])
    return result, mask_map


# ==========================================
# 第 3 层: DeepSeek LLM 兜底
# ==========================================
DEEPSEEK_SYSTEM = """你是隐私脱敏助手。严格按规则处理：

脱敏目标（必须替换为 <mask_N>）：
- 具体人名（张三、李阿姨、王大爷、赵医生、张麻子 等称呼也算人名）
- 手机号码、身份证号
- 具体详细地址（如"中关村大街1号"、"天河区"）
- 邮箱、微信号、QQ号

不脱敏（不要替换）：
- 城市名称（北京、上海、西安、武汉 等省市名）
- 通用场所（菜市场、医院、公园）
- "小美" 是AI助手名字，不需要脱敏

输出格式：
1. 先输出一行"最终脱敏文本：xxx"
2. 再输出一行"隐私实体：{json格式}"

只输出这两行，不要其他内容。"""


# ==========================================
# 加载模型
# ==========================================
print("=" * 60)
print("加载模型...")
print("=" * 60)

fp32_model = ONNXNERModel(
    str(MODEL_DIR / "model.onnx"), str(MODEL_DIR), str(MODEL_DIR / "config.json")
)
print(f"FP32 模型: {Path(MODEL_DIR / 'model.onnx').stat().st_size / 1024**2:.1f} MB")

int8_path = MODEL_DIR / "model_quantized.onnx"
HAS_INT8 = int8_path.exists()
if HAS_INT8:
    int8_model = ONNXNERModel(str(int8_path), str(MODEL_DIR), str(MODEL_DIR / "config.json"))
    print(f"INT8 模型: {int8_path.stat().st_size / 1024**2:.1f} MB")

with open(CONFIG_PATH, "r") as f:
    cfg = yaml.safe_load(f)["deepseek"]
llm = ChatDeepSeek(
    api_key=cfg["api_key"], model=cfg["model"],
    temperature=0.1, max_tokens=512, top_p=cfg["top_p"],
)
print("DeepSeek 已连接")

# ==========================================
# 测试用例
# ==========================================
TEST_CASES = [
    # ==========================================
    # 1. 基础标准类 (测试基本的 正则 + NER 协同拦截)
    # ==========================================
    "张三住在北京市海淀区中关村大街1号，电话13800138000",
    "李阿姨说王大爷昨天去了上海浦东新区人民医院",
    "我叫刘建国，身份证号110101199001011234，住在广州市天河区",
    "赵医生的电话是13912345678，他在武汉协和医院上班",
    "请把文件发到我的邮箱test123@qq.com，微信zhangsan666",
    
    # ==========================================
    # 2. 康养特征类 (包含亲属称谓、健康数据与敏感疾病)
    # ==========================================
    "快给我儿子李建军打电话，他手机是13711112222，我心脏病犯了！",
    "帮我记一下，老伴儿张翠花今天的高压是145，低压90。",
    "我儿媳妇王丽给我买的降压药放哪儿了？她住在阳光小区5栋。",
    "我的医保卡号是123456789，你能帮我查查余额吗？",
    
    # ==========================================
    # 3. 陷阱与边界类 (极度关键：测试不被误杀的实体)
    # ==========================================
    # 【测试目标】：NER 是否会把“西安”和“内江”这种需要上云查天气的城市名也给脱敏掉？
    "小美啊，今天我去兴隆菜市场碰到的张麻子说明天西安有大雨",
    "那个住建设路12号的陈老头说内江明天降温，帮我查查内江天气。",
    "帮我看看北京海淀区明天的天气，我要去找孙红梅打麻将。",
    
    # ==========================================
    # 4. 极端非标准口语类 (测试 NER 的鲁棒性和分词容错)
    # ==========================================
    # 【测试目标】：包含外号、模糊地名、连续多个实体
    "建国门那个卖菜的王胖子今天没来，不知道是不是病了。",
    "楼下那个小黑子把我老李的拐杖弄坏了，就在那个什么幸福北路那边。",
    "哎呀，二丫头刚才发微信说她下班了，微信号是erya_888。",
    
    # ==========================================
    # 5. 混合复杂逻辑类 (一段话里塞满各种类型的 PII)
    # ==========================================
    "你给13811119999发个短信，就说杭州市天河区解放路44号的房子，租给那个姓陈的老板了，租金打到建设银行6222021402001111222上。"
]

# ==========================================
# 对比测试
# ==========================================
for text in TEST_CASES:
    print(f"\n{'=' * 60}")
    print(f"输入: {text}")
    print(f"{'─' * 60}")

    # 正则
    regex_ents = regex_extract(text)
    print(f"[正则] {regex_ents}")

    # Jieba HMM
    t0 = time.perf_counter()
    jieba_ents = jieba_extract(text)
    jieba_ms = (time.perf_counter() - t0) * 1000
    jieba_masked_text, jieba_map = jieba_mask(text, jieba_ents)
    print(f"[Jieba HMM] {jieba_ents}  ({jieba_ms:.1f}ms)")

    # FP32 NER
    t0 = time.perf_counter()
    fp32_ents = fp32_model.predict(text)
    fp32_ms = (time.perf_counter() - t0) * 1000
    print(f"[FP32 NER] {fp32_ents}  ({fp32_ms:.1f}ms)")

    # INT8 NER
    if HAS_INT8:
        t0 = time.perf_counter()
        int8_ents = int8_model.predict(text)
        int8_ms = (time.perf_counter() - t0) * 1000
        print(f"[INT8 NER] {int8_ents}  ({int8_ms:.1f}ms)")
    else:
        int8_ents = []

    # 合并 + 脱敏
    fp32_merged = merge_entities(regex_ents, fp32_ents, text)
    int8_merged = merge_entities(regex_ents, int8_ents, text)

    fp32_masked, fp32_map = mask_text(text, fp32_merged)
    int8_masked, int8_map = mask_text(text, int8_merged)

    print(f"\n[FP32 脱敏] {fp32_masked}")
    print(f"[FP32 实体] {fp32_map}")
    if HAS_INT8:
        print(f"[INT8 脱敏] {int8_masked}")
        print(f"[INT8 实体] {int8_map}")

    print(f"\n[Jieba 脱敏] {jieba_masked_text}")
    print(f"[Jieba 实体] {jieba_map}")

    # # DeepSeek 兜底
    # try:
    #     messages = [
    #         SystemMessage(content=DEEPSEEK_SYSTEM),
    #         HumanMessage(content=f"原文: {text}\n自动脱敏: {fp32_masked}\n已识别实体: {json.dumps(fp32_map, ensure_ascii=False)}"),
    #     ]
    #     t0 = time.perf_counter()
    #     resp = llm.invoke(messages)
    #     llm_ms = (time.perf_counter() - t0) * 1000
    #     print(f"\n[DeepSeek 兜底] {resp.content.strip()}  ({llm_ms:.0f}ms)")
    # except Exception as e:
    #     print(f"\n[DeepSeek 失败] {e}")

print(f"\n{'=' * 60}")
print("测试完成")
print("=" * 60)
