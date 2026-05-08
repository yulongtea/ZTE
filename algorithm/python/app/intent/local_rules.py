from __future__ import annotations

import os
import re
import threading
from typing import Any, Dict, Sequence, Tuple


HOME_CONTROL_INTENTS = {
    "turn_on_light",
    "adjust_ac",
    "open_curtain",
    "control_tv",
    "play_music",
}

DEFAULT_INTENT_LABELS = [
    "turn_on_light",
    "adjust_ac",
    "open_curtain",
    "control_tv",
    "play_music",
    "set_medication",
    "query_record",
    "emergency_call",
    "check_time",
    "greeting",
    "farewell",
    "smalltalk",
]

FOOD_TERMS = (
    "西瓜", "苹果", "香蕉", "橙子", "梨", "葡萄", "草莓", "桃子", "荔枝", "芒果",
    "回锅肉", "红烧肉", "饺子", "包子", "米饭", "面条", "馄饨", "粥", "排骨汤", "鸡汤",
    "青菜", "白菜", "豆腐", "牛奶", "豆浆",
)


def _looks_like_food_craving(normalized: str) -> bool:
    if not normalized:
        return False
    if any(token in normalized for token in FOOD_TERMS):
        return True
    return bool(
        re.search(
            r"(想吃|想喝|想来点|馋|嘴馋|怀恋|怀念).{0,12}(味道|水果|西瓜|苹果|肉|菜|饭|面|汤|粥|饮料|牛奶)",
            normalized,
        )
    )

CHINESE_DIGIT_MAP = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
}

INTENT_EXAMPLES = {
    "turn_on_light": [
        "打开客厅灯",
        "把客厅灯打开",
        "帮我开一下客厅灯",
        "把卧室的灯关掉",
        "卧室灯太亮了关一下",
        "关客厅灯",
        "把灯打开",
        "开一下灯",
        "帮我把书房灯打开",
        "厨房灯关掉",
    ],
    "adjust_ac": [
        "把空调打开",
        "空调开到二十六度",
        "帮我把空调调到26度",
        "空调太冷了调高一点",
        "把空调关掉",
        "空调开制冷",
        "空调调成制热",
        "卧室空调开到28度",
    ],
    "open_curtain": [
        "把窗帘打开",
        "窗帘拉开一点",
        "把客厅窗帘拉开",
        "帮我把窗帘关上",
        "卧室窗帘拉上",
        "打开窗帘",
        "关闭窗帘",
    ],
    "control_tv": [
        "把电视打开",
        "打开电视",
        "电视关掉",
        "帮我切到三频道",
        "切换到2频道",
        "把电视声音调小一点",
        "关电视",
    ],
    "play_music": [
        "放点轻音乐",
        "来点音乐",
        "帮我播放戏曲",
        "打开音乐",
        "把音乐停一下",
        "播放新闻广播",
        "来首歌",
    ],
    "set_medication": [
        "提醒我晚上八点吃药",
        "每天早上八点提醒我吃降压药",
        "帮我设置吃药提醒",
        "记得提醒我吃药",
        "晚上九点提醒我吃药",
        "设置一个喝水提醒",
    ],
    "query_record": [
        "看看我最近的血压记录",
        "帮我查一下最近的心率",
        "我最近血糖怎么样",
        "查询一下健康记录",
        "最近的体温记录给我看看",
    ],
    "emergency_call": [
        "联系一下家属",
        "帮我联系联系人",
        "给女儿打电话",
        "帮我给儿子打个电话",
        "快联系家里人",
        "我要找紧急联系人",
        "帮我报警",
        "联系我女儿",
        "联系我儿子",
        "给我姑娘打电话",
        "让儿子回来一趟",
        "喊我女儿过来",
        "联系一下我家里人",
    ],
    "check_time": [
        "现在几点了",
        "今天星期几",
        "今天几号",
        "现在什么时间",
        "今天礼拜几",
    ],
    "greeting": [
        "你好",
        "您好",
        "早上好",
        "晚上好",
        "在吗",
        "有人吗",
    ],
    "farewell": [
        "再见",
        "拜拜",
        "先这样吧",
        "好了不用了",
        "没事了",
        "就这样",
    ],
    "smalltalk": [
        "我今天心情不太好",
        "我有点无聊",
        "我昨晚没睡好",
        "我头有点晕",
        "你是谁",
        "你能做什么",
        "一加一等于多少",
        "中国的首都是哪里",
        "我想和你聊聊天",
        "我刚和家里人吵架了",
        "太阳从哪边升起",
        "你觉得今天怎么样",
        "太极怎么打",
        "太极拳是什么",
        "太极你知道吗",
        "中国武术有哪些",
        "什么是功夫",
        "少林寺在哪里",
        "中医是怎么看病的",
        "中国有多少个朝代",
        "长城有多长",
        "月饼是怎么来的",
        "端午节为什么要吃粽子",
        "春节有什么习俗",
        "什么是太极拳",
        "太极拳有什么好处",
        "怎么学太极拳",
        "中国四大发明是什么",
        "什么是书法",
        "京剧是什么",
        "孔子是谁",
        "李白的诗有哪些",
        "红楼梦是谁写的",
        "三国演义讲的是什么",
        "西游记的故事",
        "中国菜有哪些菜系",
        "北京烤鸭怎么做",
        "太极拳和少林功夫有什么区别",
        "功夫熊猫好看吗",
        "你喜欢什么电影",
        "给我讲个故事",
        "世界上最高的山是什么",
        "月亮为什么会发光",
        "地球是圆的吗",
        "人为什么会变老",
        "什么是对联",
        "春节为什么要放鞭炮",
        "中秋节为什么要吃月饼",
        "中医的经络是什么",
        "针灸是怎么回事",
    ],
}


class _SemanticIntentRouter:
    def __init__(self) -> None:
        self._embedder = None
        self._example_labels: list[str] = []
        self._example_texts: list[str] = []
        self._example_embeddings = None
        self._load_failed = False
        self._lock = threading.Lock()

    def available(self) -> bool:
        if not _semantic_intent_enabled():
            return False
        self._ensure_index()
        return self._embedder is not None and self._example_embeddings is not None

    def score(
        self,
        text: str,
        labels: Sequence[str],
        *,
        has_question_tone: bool,
        has_home_command_tone: bool,
    ) -> Dict[str, float]:
        selected_labels = list(labels)
        scores = {label: 0.0 for label in selected_labels}
        if not _semantic_intent_enabled():
            return scores
        self._ensure_index()
        if self._embedder is None or self._example_embeddings is None:
            return scores

        try:
            query = self._embedder.embed(text)
        except Exception:
            return scores

        similarities = self._example_embeddings @ query
        grouped: Dict[str, list[float]] = {label: [] for label in selected_labels}
        for label, similarity in zip(self._example_labels, similarities):
            if label in grouped:
                grouped[label].append(float(similarity))

        for label, values in grouped.items():
            if not values:
                continue
            values.sort(reverse=True)
            top1 = (values[0] + 1.0) / 2.0
            top2 = (values[1] + 1.0) / 2.0 if len(values) > 1 else top1
            semantic_score = max(0.0, min(1.0, top1 * 0.74 + top2 * 0.26))
            if label in HOME_CONTROL_INTENTS and has_question_tone and not has_home_command_tone:
                semantic_score *= 0.62
            if label == "check_time" and any(token in text for token in ["吃药", "提醒", "药"]):
                semantic_score *= 0.55
            if label == "set_medication" and "几点" in text and not any(token in text for token in ["药", "提醒"]):
                semantic_score *= 0.58
            scores[label] = round(semantic_score, 4)
        return scores

    def _ensure_index(self) -> None:
        if not _semantic_intent_enabled():
            self._load_failed = True
            return
        if self._load_failed or self._example_embeddings is not None:
            return
        with self._lock:
            if self._load_failed or self._example_embeddings is not None:
                return
            try:
                from app.intent.embedder import BgeOnnxEmbedder

                embedder = BgeOnnxEmbedder()
                if not embedder.available():
                    self._load_failed = True
                    return

                example_labels: list[str] = []
                example_texts: list[str] = []
                for label, examples in INTENT_EXAMPLES.items():
                    for example in examples:
                        example_labels.append(label)
                        example_texts.append(normalize_text(example).lower())

                embeddings = embedder.embed_many(example_texts)
                self._embedder = embedder
                self._example_labels = example_labels
                self._example_texts = example_texts
                self._example_embeddings = embeddings
            except Exception:
                self._load_failed = True


def _semantic_intent_enabled() -> bool:
    raw = os.getenv("INTENT_ENABLE_SEMANTIC_ROUTER", "1").strip().lower()
    return raw in {"1", "true", "yes", "on"}


_SEMANTIC_ROUTER: _SemanticIntentRouter | None = None


def _get_semantic_router() -> _SemanticIntentRouter:
    global _SEMANTIC_ROUTER
    if _SEMANTIC_ROUTER is None:
        _SEMANTIC_ROUTER = _SemanticIntentRouter()
    return _SEMANTIC_ROUTER


def normalize_text(text: str) -> str:
    normalized = str(text or "").strip()
    replacements = {
        "开下": "打开",
        "开一下": "打开",
        "开一开": "打开",
        "开开": "打开",
        "关下": "关闭",
        "关一下": "关闭",
        "关一关": "关闭",
        "关上": "关闭",
        "关了": "关闭",
        "停一下": "停止",
        "停一停": "停止",
        "停了": "停止",
        "拉开一点": "打开窗帘",
        "拉上一点": "关闭窗帘",
        "把灯打开": "打开灯",
        "把灯关掉": "关闭灯",
        "把灯关闭": "关闭灯",
        "把客厅灯打开": "打开客厅灯",
        "把客厅灯关掉": "关闭客厅灯",
        "把客厅灯关闭": "关闭客厅灯",
        "把卧室灯打开": "打开卧室灯",
        "把卧室灯关掉": "关闭卧室灯",
        "把卧室灯关闭": "关闭卧室灯",
    }
    for src, dst in replacements.items():
        normalized = normalized.replace(src, dst)
    normalized = re.sub(r"[，,；;：:]+", " ", normalized)
    normalized = re.sub(r"\s+", " ", normalized).strip()
    return normalized


def _parse_chinese_number(raw: str) -> int | None:
    text = str(raw or "").strip()
    if not text:
        return None
    if text.isdigit():
        return int(text)
    if text == "十":
        return 10
    if "十" in text:
        left, right = text.split("十", 1)
        tens = CHINESE_DIGIT_MAP.get(left, 1 if left == "" else None)
        ones = CHINESE_DIGIT_MAP.get(right, 0 if right == "" else None)
        if tens is None or ones is None:
            return None
        return tens * 10 + ones
    if len(text) == 1:
        return CHINESE_DIGIT_MAP.get(text)
    return None


def _extract_clock_time(normalized: str) -> str | None:
    match = re.search(r"(早上|上午|中午|下午|晚上)?\s*([零一二两三四五六七八九十\d]{1,3})\s*点(?:\s*([零一二两三四五六七八九十\d]{1,3})\s*分?)?", normalized)
    if not match:
        return None
    period = match.group(1) or ""
    hour = _parse_chinese_number(match.group(2))
    minute = _parse_chinese_number(match.group(3) or "零")
    if hour is None or minute is None:
        return None
    if period in {"下午", "晚上"} and hour < 12:
        hour += 12
    if period == "中午" and hour < 11:
        hour += 12
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"


def _extract_relative_minutes(normalized: str) -> int | None:
    text = str(normalized or "").strip()
    if not text:
        return None

    if "半小时后" in text:
        return 30

    minute_match = re.search(r"([零一二两三四五六七八九十百\d]{1,4})\s*(分钟|分)\s*后", text)
    if minute_match:
        value = _parse_chinese_number(minute_match.group(1))
        if value is not None and value > 0:
            return value

    hour_match = re.search(r"([零一二两三四五六七八九十百\d]{1,4})\s*(小时|钟头)\s*后", text)
    if hour_match:
        value = _parse_chinese_number(hour_match.group(1))
        if value is not None and value > 0:
            return value * 60

    return None


def _extract_reminder_task(normalized: str) -> str:
    text = str(normalized or "").strip()
    if not text:
        return "提醒"

    explicit_patterns = [
        r"(吃(?:头孢|阿司匹林|布洛芬|胰岛素|维生素[A片BCE]?)[^\s，。！？]{0,8})",
        r"(服用(?:头孢|阿司匹林|布洛芬|胰岛素|维生素[A片BCE]?)[^\s，。！？]{0,8})",
        r"(吃[^\s，。！？]{1,16}?(?:药|片|胶囊|颗粒|口服液|糖浆|头孢|阿司匹林|布洛芬|胰岛素|维生素[A片BCE]?))",
        r"(服用[^\s，。！？]{1,16}?(?:药|片|胶囊|颗粒|口服液|糖浆|头孢|阿司匹林|布洛芬|胰岛素|维生素[A片BCE]?))",
        r"(喝水)",
        r"(量血压|测血压|量血糖|测血糖|量体温|测体温)",
    ]
    for pattern in explicit_patterns:
        match = re.search(pattern, text)
        if match:
            return match.group(1)

    reminder_noun = re.search(r"([^\s，。！？]{1,12})(?:提醒|闹钟)", text)
    if reminder_noun:
        candidate = reminder_noun.group(1).strip()
        if candidate and candidate not in {"一个", "一下", "我", "帮我", "设置", "定个", "定一个"}:
            return candidate

    if "吃药" in text:
        return "吃药"
    return "提醒"


def _extract_record_type(normalized: str) -> str | None:
    text = str(normalized or "").strip()
    mapping = [
        (("血压",), "blood_pressure"),
        (("血糖", "血糖值"), "blood_sugar"),
        (("心率", "心跳", "脉搏"), "heart_rate"),
        (("体温", "发烧", "温度"), "temperature"),
    ]
    for aliases, record_type in mapping:
        if any(token in text for token in aliases):
            return record_type
    return None


def _extract_record_window_days(normalized: str) -> int | None:
    text = str(normalized or "").strip()
    if any(token in text for token in ["今天", "今日"]):
        return 1
    if "昨天" in text:
        return 2
    if any(token in text for token in ["最近一周", "近一周", "过去一周", "本周"]):
        return 7
    if any(token in text for token in ["最近半个月", "近半个月"]):
        return 15
    if any(token in text for token in ["最近一个月", "近一个月", "这个月"]):
        return 30

    match = re.search(r"(最近|近|过去)\s*([零一二两三四五六七八九十百\d]{1,4})\s*(天|周)", text)
    if not match:
        return None
    value = _parse_chinese_number(match.group(2))
    if value is None or value <= 0:
        return None
    unit = match.group(3)
    return value * 7 if unit == "周" else value


def _has_question_tone(normalized: str) -> bool:
    return any(
        token in normalized
        for token in ["为什么", "怎么", "是不是", "会不会", "能不能", "什么", "咋", "吗", "呢", "如何"]
    )


def _has_home_command_tone(normalized: str) -> bool:
    return bool(
        re.search(
            r"(^|\s)(打开|关闭|关掉|关上|开启|播放|停止|调到|调成|开到|设到|设成|切到|切换到|来点|放点|帮我|请|麻烦|把)",
            normalized,
        )
        or re.search(r"把.+(打开|关闭|关掉|关上|拉开|拉上|播放|停止|调到|调成|开到|设到|切到)", normalized)
        or re.search(r"(灯|灯光|窗帘|空调|电视|音乐).*(打开|关闭|关掉|关上|开启|拉开|拉上|开一下|关一下|开到|调到|调成|播放|停止)", normalized)
        or re.search(r"(打开|关闭|关掉|关上|开启|拉开|拉上|开一下|关一下|开到|调到|调成|停止).*(灯|灯光|窗帘|空调|电视|音乐)", normalized)
    )


def _heuristic_intent_scores(normalized: str, selected_labels: Sequence[str]) -> Dict[str, float]:
    scores = {label: 0.0 for label in selected_labels}
    has_question_tone = _has_question_tone(normalized)
    has_home_command_tone = _has_home_command_tone(normalized)

    def boost(label: str, score: float) -> None:
        if label in scores:
            scores[label] = max(scores[label], score)

    if any(token in normalized for token in ["灯", "灯光"]):
        boost("turn_on_light", 0.92 if has_home_command_tone else (0.54 if has_question_tone else 0.72))
    if "窗帘" in normalized:
        boost("open_curtain", 0.92 if has_home_command_tone else (0.54 if has_question_tone else 0.72))
    if "空调" in normalized:
        boost("adjust_ac", 0.92 if has_home_command_tone else (0.54 if has_question_tone else 0.72))
    if "电视" in normalized or "频道" in normalized:
        boost("control_tv", 0.9 if has_home_command_tone else (0.54 if has_question_tone else 0.72))
    if re.search(r"(看|看个|看场|我要看|想看|换到?|切到?|调到?)\s*(球|足球|篮球|比赛|足球比赛|篮球比赛|央视|新闻|新闻联播|电影|综艺|电视剧|春晚|直播|节目|动漫|动画片|纪录片|天气预报)", normalized):
        boost("control_tv", 0.9 if has_home_command_tone else (0.54 if has_question_tone else 0.72))
    if any(token in normalized for token in ["音乐", "歌曲", "轻音乐", "戏曲", "广播", "黄梅戏", "京剧", "豫剧", "越剧", "评剧", "昆曲", "二人转", "民歌", "流行歌", "民乐", "红歌", "交响乐", "钢琴曲"]):
        boost("play_music", 0.88 if has_home_command_tone else (0.54 if has_question_tone else 0.7))
    elif re.search(r"(听|播放|放|来首|来点|唱)\s*(.+?歌|.+曲|.+戏|.+乐)", normalized) and not re.search(r"(故事|说话|声音)", normalized):
        boost("play_music", 0.82 if has_home_command_tone else (0.54 if has_question_tone else 0.68))

    if any(token in normalized for token in ["血压", "心率", "血糖", "体温", "记录", "病历", "健康记录", "查询"]):
        if re.search(r"(能吃|吃什么|可以吃|饮食|忌口|食物|水果|菜|营养|补|注意什么|建议|怎么办)", normalized):
            boost("smalltalk", 0.88)
        else:
            boost("query_record", 0.9)
    if any(token in normalized for token in ["药", "吃药", "用药", "提醒", "几点"]):
        boost("set_medication", 0.88)
    if any(token in normalized for token in ["救命", "报警", "急救", "联系人", "联系家属", "120"]) or re.search(r"联系.*家属", normalized):
        boost("emergency_call", 0.94)
    elif "摔倒" in normalized:
        if re.search(r"(摔倒了|跌倒了|站不起来|起不来|快报警|快联系|快叫|联系家属|联系联系人|叫救护车)", normalized):
            boost("emergency_call", 0.94)
        elif re.search(r"(担心|害怕|怕).{0,8}摔倒", normalized):
            boost("smalltalk", 0.86)

    if re.fullmatch(r"(你好|您好|在吗|有人吗|早上好|晚上好|嗨|hello|hi)+", normalized):
        boost("greeting", 0.88)

    if any(token in normalized for token in ["再见", "拜拜", "没事了", "不用了", "就这样", "好了"]):
        boost("farewell", 0.88)

    if any(token in normalized for token in ["谢谢", "辛苦了", "麻烦你了", "多谢"]):
        boost("smalltalk", 0.85)

    if _looks_like_food_craving(normalized):
        boost("smalltalk", 0.9)

    if any(
        token in normalized
        for token in [
            "无聊",
            "孤单",
            "没意思",
            "心情不好",
            "心情差",
            "情绪差",
            "不开心",
            "难过",
            "郁闷",
            "睡不着",
            "失眠",
            "没睡好",
            "睡不好",
            "胸闷",
            "头晕",
            "不舒服",
            "难受",
            "吵架",
            "拌嘴",
        ]
    ) or re.search(r"(心情.*差|情绪.*差|头.*晕|胸.*闷|睡.*不着|没睡好|睡不好)", normalized):
        boost("smalltalk", 0.82)

    if any(token in normalized for token in ["几点了", "现在几点", "什么时间"]):
        boost("check_time", 0.92)
    elif "几点" in normalized and "吃药" not in normalized and "药" not in normalized:
        boost("check_time", 0.88)

    if any(token in normalized for token in ["你是谁", "你叫什么", "什么名字"]):
        boost("smalltalk", 0.9)

    if has_question_tone and not has_home_command_tone:
        boost("smalltalk", 0.74)

    if max(scores.values() or [0.0]) == 0.0:
        boost("smalltalk", 0.6)

    return scores


def classify_intent(text: str, labels: Sequence[str] | None = None) -> Tuple[str, Dict[str, float]]:
    normalized = normalize_text(text).lower()
    selected_labels = list(labels) if labels else list(DEFAULT_INTENT_LABELS)
    has_question_tone = _has_question_tone(normalized)
    has_home_command_tone = _has_home_command_tone(normalized)
    pure_greeting = bool(re.fullmatch(r"(你好|您好|在吗|有人吗|早上好|晚上好|嗨|hello|hi)+", normalized))
    has_medication_cue = any(token in normalized for token in ["药", "吃药", "用药", "提醒", "闹钟"])
    has_food_craving = _looks_like_food_craving(normalized)
    has_schedule_narration = bool(
        re.search(r"(来看我|来看看我|来看您|体检|复查|去医院|去社区医院|看医生|来家里)", normalized)
    )

    heuristic_scores = _heuristic_intent_scores(normalized, selected_labels)
    semantic_scores = _get_semantic_router().score(
        normalized,
        selected_labels,
        has_question_tone=has_question_tone,
        has_home_command_tone=has_home_command_tone,
    )

    scores: Dict[str, float] = {}
    for label in selected_labels:
        heuristic = heuristic_scores.get(label, 0.0)
        semantic = semantic_scores.get(label, 0.0)
        if heuristic > 0.0 and semantic > 0.0:
            combined = max(heuristic, min(1.0, heuristic * 0.58 + semantic * 0.54))
        else:
            combined = max(heuristic, semantic)
        scores[label] = round(combined, 4)

    if has_question_tone and not has_home_command_tone:
        for label in HOME_CONTROL_INTENTS:
            if label in scores:
                scores[label] = round(scores[label] * 0.7, 4)
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.72)

    if "greeting" in scores and not pure_greeting:
        scores["greeting"] = round(scores["greeting"] * 0.45, 4)

    if "check_time" in scores and any(token in normalized for token in ["吃药", "提醒", "用药"]):
        scores["check_time"] = round(scores["check_time"] * 0.5, 4)
    if "set_medication" in scores and "几点" in normalized and not any(token in normalized for token in ["药", "提醒"]):
        scores["set_medication"] = round(scores["set_medication"] * 0.55, 4)
    if "set_medication" in scores and not has_medication_cue:
        scores["set_medication"] = round(scores["set_medication"] * (0.18 if has_schedule_narration else 0.38), 4)
    if has_food_craving:
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.9)
        if "check_time" in scores:
            scores["check_time"] = round(scores["check_time"] * 0.35, 4)
        if "set_medication" in scores and not has_medication_cue:
            scores["set_medication"] = round(scores["set_medication"] * 0.12, 4)
    if re.search(r"(想女儿|想儿子|想老伴|想家人|想我女儿|想我儿子)", normalized):
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.9)
        if "emergency_call" in scores and not re.search(r"(联系|打电话|拨|叫|喊|通知|找|过来|回来)", normalized):
            scores["emergency_call"] = round(scores["emergency_call"] * 0.08, 4)
    if re.search(r"(我女儿|我儿子|我老伴|我爱人).*(喜欢|爱吃|以前|那会儿|小时候)", normalized):
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.84)
        if "emergency_call" in scores and not re.search(r"(联系|打电话|拨|叫|喊|通知|找|过来|回来)", normalized):
            scores["emergency_call"] = round(scores["emergency_call"] * 0.12, 4)
    if "smalltalk" in scores and has_schedule_narration and not has_medication_cue:
        scores["smalltalk"] = max(scores["smalltalk"], 0.72)
    if re.match(r"(我叫|我今年|我不喜欢|我喜欢|我儿子叫|我女儿叫|我老伴叫)", normalized):
        if "emergency_call" in scores and not re.search(r"(报警|120|急救|救命|联系人|联系家属)", normalized):
            scores["emergency_call"] = round(scores["emergency_call"] * 0.08, 4)
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.88)
    if re.search(r"(他|她|他们|她们|我儿子|我女儿|我老伴|我爱人).*(是谁来着|做什么的|在哪里上班|明天来吗|谁会来看我)", normalized):
        if "emergency_call" in scores and not re.search(r"(报警|120|急救|救命|联系家属|联系人)", normalized):
            scores["emergency_call"] = round(scores["emergency_call"] * 0.12, 4)
        if "smalltalk" in scores:
            scores["smalltalk"] = max(scores["smalltalk"], 0.86)

    if max(scores.values() or [0.0]) == 0.0 and "smalltalk" in scores:
        scores["smalltalk"] = 0.6

    label = max(scores.items(), key=lambda kv: kv[1])[0]
    return label, scores


def extract_slots(text: str, intent: str) -> Dict[str, Any]:
    normalized = normalize_text(text)
    slots: Dict[str, Any] = {}

    for room in ["客厅", "卧室", "厨房", "卫生间", "阳台", "书房"]:
        if room in normalized:
            slots["location"] = room
            break

    if re.search(r"(关闭|关掉|关上|关了|停止|停了|拉上|^关|关(?:客厅|卧室|厨房|卫生间|阳台|书房)?(?:灯|灯光|窗帘|空调|电视|音乐))", normalized):
        slots["action"] = "关闭"
    elif re.search(r"(打开|开启|播放|来点|放点|拉开|开到|调到|调成|^开|开(?:客厅|卧室|厨房|卫生间|阳台|书房)?(?:灯|灯光|窗帘|空调|电视))", normalized):
        slots["action"] = "打开"

    if intent == "adjust_ac":
        temp_match = re.search(r"(\d{2}|[一二两三四五六七八九十]{1,3})\s*度", normalized)
        if temp_match:
            parsed_temp = _parse_chinese_number(temp_match.group(1))
            if parsed_temp is not None:
                slots["temperature"] = parsed_temp
            slots.setdefault("action", "打开")
        mode_match = re.search(r"(制冷|制热|除湿|送风)", normalized)
        if mode_match:
            slots["mode"] = mode_match.group(1)

    if intent == "control_tv":
        channel_match = re.search(r"(\d{1,3})\s*频道", normalized)
        if channel_match:
            slots["channel"] = int(channel_match.group(1))
        else:
            cctv_match = re.search(r"(?i)cctv\s*(\d{1,3})", normalized)
            if cctv_match:
                slots["channel"] = int(cctv_match.group(1))
            else:
                plain_match = re.search(r"(?:看|切到?|换到?|调到?)\s*(\d{1,3})\s*(?:台|频道)?", normalized)
                if plain_match:
                    slots["channel"] = int(plain_match.group(1))

    if intent == "play_music":
        genre_match = re.search(r"(轻音乐|儿歌|戏曲|广播|黄梅戏|京剧|豫剧|越剧|评剧|昆曲|二人转|民歌|流行|摇滚|古典|民乐|红歌)", normalized)
        if genre_match:
            slots["genre"] = genre_match.group(1)
        elif "音乐" in normalized or "歌曲" in normalized:
            song_match = re.search(r"(播放|放|听)\s*(.+?)(?:音乐|歌曲)?$", normalized)
            if song_match and song_match.group(2):
                candidate = song_match.group(2).strip()
                if candidate and candidate not in {"音乐", "歌曲"}:
                    slots["song"] = candidate
        else:
            listen_match = re.search(r"(听|播放|放|来点|来首|来个|想要|想听|换)\s*(.+)$", normalized)
            if listen_match and listen_match.group(2):
                candidate = listen_match.group(2).strip()
                if candidate and len(candidate) >= 2 and candidate not in {"音乐", "歌曲", "一下", "一个"}:
                    slots["song"] = candidate

    if intent == "turn_on_light":
        slots.setdefault("action", "打开")
    if intent == "open_curtain":
        slots.setdefault("action", "打开")
    if intent == "control_tv" and "channel" not in slots:
        slots.setdefault("action", "打开")
    if intent == "play_music":
        slots.setdefault("action", "打开")
        if "genre" not in slots and "song" not in slots and slots.get("action") != "关闭":
            slots["genre"] = "轻音乐"
    if intent == "set_medication":
        reminder_time = _extract_clock_time(normalized)
        if reminder_time:
            slots["reminderTime"] = reminder_time
        relative_minutes = _extract_relative_minutes(normalized)
        if relative_minutes is not None:
            slots["minutes"] = relative_minutes
        if any(token in normalized for token in ["每天", "每日"]):
            slots["frequency"] = "daily"
        elif any(token in normalized for token in ["每周", "每星期"]):
            slots["frequency"] = "weekly"
        slots["task"] = _extract_reminder_task(normalized)

    if intent == "query_record":
        record_type = _extract_record_type(normalized)
        if record_type:
            slots["recordType"] = record_type
        days = _extract_record_window_days(normalized)
        if days is not None:
            slots["days"] = days
        if any(token in normalized for token in ["最近", "近", "过去", "最新"]):
            slots["limit"] = 10
        else:
            slots["limit"] = 5

    return slots


def infer_intent_and_slots(text: str, labels: Sequence[str] | None = None) -> Tuple[str, Dict[str, float], Dict[str, Any]]:
    label, scores = classify_intent(text, labels=labels)
    return label, scores, extract_slots(text, label)


def looks_like_unclear_short_asr(text: str, intent_label: str, confidence: float) -> bool:
    normalized = normalize_text(text)
    if not normalized:
        return True
    chinese_chars = re.findall(r"[\u4e00-\u9fff]", normalized)
    ascii_letters = re.findall(r"[A-Za-z]", normalized)
    if ascii_letters and not chinese_chars and len(normalized) <= 16 and confidence < 0.7:
        return True
    return False
