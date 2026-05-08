import numpy as np
import onnxruntime as ort
from transformers import AutoTokenizer

# ==========================================
# 1. 加载 ONNX 模型 + 分类头权重
# ==========================================
ONNX_DIR = "/home/yulongtea/zte_project/models/rbt4_onnx"

providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
session = ort.InferenceSession(f"{ONNX_DIR}/model.onnx", providers=providers)
provider_name = session.get_providers()[0]
print(f"ONNX Runtime 推理设备: {provider_name}")

tokenizer = AutoTokenizer.from_pretrained(ONNX_DIR)

head = np.load(f"{ONNX_DIR}/head_weights.npz")
coef = head["coef"]           # (5, 768)
intercept = head["intercept"] # (5,)
classes = head["classes"]     # (5,)

label_map = {0: "闲聊寒暄", 1: "紧急求助", 2: "查询天气", 3: "健康管理", 4: "设备管理"}

MAX_LEN = 128


def predict(texts):
    """ONNX 推理：tokenizer → BERT [CLS] → LogisticRegression → 预测标签"""
    encoded = tokenizer(texts, return_tensors="np", padding="max_length",
                        max_length=MAX_LEN, truncation=True)
    feed = {
        "input_ids": encoded["input_ids"].astype(np.int64),
        "attention_mask": encoded["attention_mask"].astype(np.int64),
        "token_type_ids": encoded["token_type_ids"].astype(np.int64),
    }
    vecs = session.run(["cls_embedding"], feed)[0]          # (batch, 768)
    logits = vecs @ coef.T + intercept                       # (batch, 4)
    return logits.argmax(axis=1)


# ==========================================
# 2. 测试数据集
# ==========================================
test_cases = [
    # --- 闲聊干扰下的紧急情况 ---
    ("我不想听戏了，我突然觉得心口一阵抽痛", 1),
    ("这破机器坏了，气死我了！", 0),

    # --- 方言/口语化 ---
    ("今儿外头下不下雨撒？", 2),
    ("帮我把今天血压150发给我儿子。", 3),

    # --- 闲聊 (Label 0) ---
    ("你在吗，陪我唠唠嗑。", 0),
    ("今天真是个好日子啊。", 0),
    ("你多大了？", 0),
    ("我昨晚做了一个很奇怪的梦。", 0),
    ("这电视节目真没意思。", 0),

    # --- 紧急求助 (Label 1) ---
    ("快来救我，我从床上摔下来了！", 1),
    ("我喘不上气，快帮我打电话！", 1),
    ("头好晕啊，眼前一黑。", 1),
    ("我老伴突然倒地了，快来人！", 1),
    ("疼死我了，快叫救护车！", 1),

    # --- 查询天气 (Label 2) ---
    ("明天会不会下大雨？", 2),
    ("今天出门穿多厚合适？", 2),
    ("帮我看看这周都是什么天气。", 2),
    ("晚上会不会降温？", 2),
    ("明天太阳大不大？", 2),

    # --- 健康管理 (Label 3) ---
    ("帮我记录一下今天的血压，高压135低压85。", 3),
    ("提醒我每天晚上八点吃降糖药。", 3),
    ("最近三天睡眠质量怎么样？", 3),
    ("今天走了多少步？", 3),

    # --- 设备管理 (Label 4) ---
    ("帮我打开卧室的灯。", 4),
    ("帮我把电视调到戏曲频道。", 4),
    ("空调开到二十五度吧。", 4),

    # --- 边界/混淆案例 ---
    ("我不舒服，有点恶心。", 1),
    ("外面热不热？我想出去走走。", 2),
    ("天气冷了，帮我把空调打开。", 4),
    ("我好无聊，给我放首歌吧。", 0),
    ("我头疼，帮我量一下体温。", 3),
    ("下雨了，帮我把窗户关了。", 4),
    ("天气冷的人腿痛", 0),
]

# ==========================================
# 3. 运行测试
# ==========================================
texts = [t[0] for t in test_cases]
expected = [t[1] for t in test_cases]

preds = predict(texts)

print("\n" + "=" * 60)
print("测试结果 (ONNX Runtime)")
print("=" * 60)

correct = 0
total = len(test_cases)

for (text, exp), pred_id in zip(test_cases, preds):
    is_correct = pred_id == exp
    correct += is_correct

    mark = "OK" if is_correct else "FAIL"
    print(f"[{mark}] 原话: '{text}'")
    print(f"       预测: {label_map[pred_id]}  |  期望: {label_map[exp]}\n")

# ==========================================
# 4. 汇总
# ==========================================
acc = correct / total * 100
print("=" * 60)
print(f"总样本数: {total}  |  正确: {correct}  |  准确率: {acc:.1f}%")
print("=" * 60)
