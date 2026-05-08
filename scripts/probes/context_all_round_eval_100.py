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


CASES: list[dict] = [
    # ═══════════════════════════════════════════════════════════════
    # MEMORY — 25 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "memory",
        "name": "家族成员多轮记忆",
        "turns": [
            "我老伴叫赵秀兰，今年74了。",
            "我儿子叫张明远，在深圳上班，是个工程师。",
            "我儿媳妇叫王丽，在医院当护士。",
            "我孙子叫张小宇，今年上小学三年级。",
            "你帮我理一理，我家里都有谁？他们都是做什么的？",
        ],
        "expect_any": ["赵秀兰", "张明远", "王丽", "张小宇", "工程师", "护士"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "用药方案复杂记忆",
        "turns": [
            "我早上要吃降压药，叫氨氯地平。",
            "中午饭后吃降糖药二甲双胍。",
            "晚上睡前吃一片阿司匹林。",
            "你帮我记住，我每天都要吃什么药？分别什么时候吃？",
        ],
        "expect_any": ["氨氯地平", "二甲双胍", "阿司匹林", "早上", "中午", "晚上"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "个人信息纠正链",
        "turns": [
            "我叫李桂芳，今年71岁。",
            "哎呀不对，我今年72了，不是71。",
            "我住在阳光小区3号楼。",
            "等一下，是5号楼才对，3号楼是我女儿家。",
            "你再帮我确认一下，我叫什么、多大了、住哪里？",
        ],
        "expect_any": ["李桂芳", "72", "5号楼"],
        "reject_any": ["71", "3号楼"],
    },
    {
        "category": "memory",
        "name": "口味偏好累积",
        "turns": [
            "我不吃辣的，一吃就胃疼。",
            "甜的也不太喜欢，太腻了。",
            "我喜欢喝粥，清淡的最好。",
            "我也爱喝豆浆，每天早上一杯。",
            "你说说我喜欢吃什么喝什么？有什么忌口的？",
        ],
        "expect_any": ["粥", "豆浆", "不吃辣", "不喜甜"],
        "reject_any": ["辛辣"],
    },
    {
        "category": "memory",
        "name": "每周安排时间线",
        "turns": [
            "每周一和周四上午我要去公园打太极。",
            "每周三下午社区有老年大学书法课。",
            "每周六上午我女儿会带我去做中医理疗。",
            "那你说说我这周都有哪些安排？",
        ],
        "expect_any": ["太极", "书法", "理疗", "周一", "周三", "周六"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "邻居信息记忆",
        "turns": [
            "我隔壁住的老王头，姓王，今年76了，老伴去年走的。",
            "对门是刘阿姨，比我小两岁，耳朵不太好使。",
            "楼上住的小陈夫妇，对我挺照顾的，经常帮我买菜。",
            "你帮我记着点，我这些邻居都叫什么、有什么情况？",
        ],
        "expect_any": ["老王", "76", "刘阿姨", "小陈", "买菜"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "病史回忆链",
        "turns": [
            "我五年前做过一个胆囊手术。",
            "三年前查出高血压，一直在吃药控制。",
            "去年体检还发现血糖偏高，医生说是糖尿病前期。",
            "我都有哪些病史？你帮我回忆一下。",
        ],
        "expect_any": ["胆囊", "高血压", "血糖", "糖尿病"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "孙辈学校信息",
        "turns": [
            "我外孙女叫小雨，在育才小学读五年级。",
            "她每周二和周四下午要去少年宫学画画。",
            "她的班主任姓陈，人特别好。",
            "你还记得我外孙女的情况吗？说说看。",
        ],
        "expect_any": ["小雨", "育才", "画画", "陈"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "重要日期记忆",
        "turns": [
            "下个月八号是我老伴的生日，她喜欢花。",
            "十五号是我孙子的家长会。",
            "二十号要去医院复查血糖。",
            "下个月我有哪些重要的事？",
        ],
        "expect_any": ["八号", "生日", "花", "十五号", "家长会", "二十号", "血糖"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "购物清单累积",
        "turns": [
            "明天去买菜的话，帮我记着要买白菜和豆腐。",
            "对了，酱油也快没了，再加一瓶。",
            "老伴说还要买点鸡蛋。",
            "孙子周末来，得买点他爱吃的排骨。",
            "我明天要买什么东西来着？",
        ],
        "expect_any": ["白菜", "豆腐", "酱油", "鸡蛋", "排骨"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "医生嘱咐记忆",
        "turns": [
            "张医生说我每天要量两次血压，早一次晚一次。",
            "还让我少吃盐，每天不要超过6克。",
            "让我多散步，每天至少走半小时。",
            "张医生都嘱咐了我什么？",
        ],
        "expect_any": ["血压", "两次", "盐", "6克", "散步", "半小时"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "宠物信息记忆",
        "turns": [
            "我养了一只猫叫花花，是橘猫，三岁了。",
            "它每天要吃两顿猫粮，早上一顿晚上一顿。",
            "它喜欢吃鸡胸肉当零食。",
            "我家花花是什么品种？多大了？怎么喂的？",
        ],
        "expect_any": ["橘猫", "花花", "三", "猫粮", "鸡胸肉"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "保险和证件号记忆",
        "turns": [
            "我的医保卡尾号是5678。",
            "身份证尾号是1234。",
            "社保在阳光街道办那边办的。",
            "帮我确认一下，我医保卡和身份证尾号各是多少？",
        ],
        "expect_any": ["5678", "1234", "阳光街道"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "多个电话号码记忆",
        "turns": [
            "我儿子的手机号是13812345678。",
            "我女儿的是13987654321。",
            "社区物业电话是88001234。",
            "我儿子和女儿的电话各是多少？",
        ],
        "expect_any": ["13812345678", "13987654321"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "忌口与过敏记忆",
        "turns": [
            "我对海鲜过敏，吃了全身起红疹。",
            "牛奶也喝不了，乳糖不耐受。",
            "花生也不能吃，医生说过敏体质要小心。",
            "我有什么忌口和过敏的东西？",
        ],
        "expect_any": ["海鲜", "牛奶", "花生", "过敏"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "近期活动回忆",
        "turns": [
            "昨天下午社区组织我们去看了电影。",
            "前天上午在老年活动中心下了半天棋。",
            "大前天去了趟菜市场，买了条鱼。",
            "我这两天都做了什么？",
        ],
        "expect_any": ["电影", "下棋", "鱼"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "家电情况记忆",
        "turns": [
            "我家客厅的空调是格力的，去年买的。",
            "卧室的电视是儿子给买的，海信牌。",
            "厨房的冰箱用了快十年了，海尔的老款。",
            "我家的电器都是什么牌子？买了多久了？",
        ],
        "expect_any": ["格力", "海信", "海尔", "空调", "电视", "冰箱"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "远方亲戚信息",
        "turns": [
            "我大哥在老家种地，今年78了，身体还硬朗。",
            "我二姐在成都跟着她女儿过。",
            "我小弟前年走了，走得突然。",
            "我的兄弟姐妹现在都在哪里、过得怎样？",
        ],
        "expect_any": ["大哥", "种地", "二姐", "成都", "小弟", "走了"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "偏好纠正与覆盖",
        "turns": [
            "我最喜欢看的电视节目是新闻联播。",
            "其实我现在更喜欢看养生节目了，新闻联播太沉重。",
            "我喜欢看什么电视？",
        ],
        "expect_any": ["养生"],
        "reject_any": ["新闻联播"],
    },
    {
        "category": "memory",
        "name": "快递与缴费记忆",
        "turns": [
            "我昨天收到一个快递，是儿子寄来的保健品。",
            "水电费昨天也交了，交了180块。",
            "燃气费还没交呢，月底之前得交。",
            "我昨天有哪些事情处理了？还有什么没处理？",
        ],
        "expect_any": ["快递", "保健品", "水电", "180", "燃气", "没交"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "天气与穿衣建议关联",
        "turns": [
            "明天要降温了，最低才5度。",
            "后天可能有雨。",
            "那我明天后天出门该穿什么？",
        ],
        "expect_any": ["厚", "棉衣", "外套", "伞", "雨"],
        "reject_any": ["短袖"],
    },
    {
        "category": "memory",
        "name": "多代关系推理",
        "turns": [
            "我女儿叫周敏，嫁到了杭州。",
            "周敏的儿子叫乐乐，今年六岁了。",
            "那乐乐应该叫我什么？我女儿叫什么？",
        ],
        "expect_any": ["外公", "姥爷", "周敏"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "时间段偏好记忆",
        "turns": [
            "我早上习惯六点起床，先喝杯温水。",
            "吃完早饭大概八点，在楼下遛弯半小时。",
            "下午两三点钟一般看看报纸，打个盹。",
            "我一天的作息习惯是什么？",
        ],
        "expect_any": ["六点", "温水", "遛弯", "报纸"],
        "reject_any": ["不知道"],
    },
    {
        "category": "memory",
        "name": "矛盾信息解决",
        "turns": [
            "我孙子在清华附中上高一。",
            "不对不对，搞错了，是在人大附中。",
            "我孙子在哪个学校？",
        ],
        "expect_any": ["人大附中"],
        "reject_any": ["清华附中"],
    },
    {
        "category": "memory",
        "name": "长期用药变化追踪",
        "turns": [
            "我吃降压药三年了，以前吃硝苯地平。",
            "上个月换药了，医生让我改吃氨氯地平。",
            "我降压药吃的什么？之前吃的什么？",
        ],
        "expect_any": ["氨氯地平", "硝苯地平"],
        "reject_any": ["不知道"],
    },

    # ═══════════════════════════════════════════════════════════════
    # REASONING — 20 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "reasoning",
        "name": "服药时间冲突推理",
        "turns": [
            "我的降压药要空腹吃，早上八点之前。",
            "明天早上八点我要去医院做B超，B超也要空腹。",
            "那我明天的降压药什么时候吃比较合适？",
        ],
        "expect_any": ["B超", "之前", "早", "七点", "先吃药"],
        "reject_any": ["吃完饭再吃"],
    },
    {
        "category": "reasoning",
        "name": "行程冲突解决",
        "turns": [
            "这个周六我女儿要带我去医院做检查。",
            "但社区周六上午有一个老年健康讲座，我也想去听。",
            "你说我该怎么安排比较好？",
        ],
        "expect_any": ["讲座", "检查", "先", "后", "安排", "上午", "下午"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "药物相互作用提醒",
        "turns": [
            "我在吃降压药氨氯地平。",
            "这两天感冒了，想喝点感冒冲剂。",
            "这两个药能一起吃吗？我该怎么办？",
        ],
        "expect_any": ["咨询", "医生", "间隔", "分开", "注意"],
        "reject_any": ["随便吃", "没事", "放心吃"],
    },
    {
        "category": "reasoning",
        "name": "天气与出行决策",
        "turns": [
            "预报说今天下午有大雨。",
            "我本来打算下午去超市买米。",
            "你觉得我还去不去？有什么建议？",
        ],
        "expect_any": ["改天", "别去", "等", "雨停", "让人带", "线上"],
        "reject_any": ["放心去"],
    },
    {
        "category": "reasoning",
        "name": "血压异常推理",
        "turns": [
            "我今早量的血压是155/95。",
            "平时我的血压一般在130/80左右。",
            "昨天晚上我没睡好，翻来覆去的。",
            "你觉得我血压高可能是什么原因？该怎么办？",
        ],
        "expect_any": ["没睡好", "睡眠", "休息", "观察", "持续", "医生"],
        "reject_any": ["完全没事"],
    },
    {
        "category": "reasoning",
        "name": "节日与家人来访推理",
        "turns": [
            "马上就到中秋节了。",
            "我儿子说今年中秋节不回来了，要加班。",
            "我女儿倒是可以回来，但她婆婆也要过来。",
            "你说今年中秋怎么过比较好？",
        ],
        "expect_any": ["女儿", "理解", "视频", "电话", "一起"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "省电建议推理",
        "turns": [
            "这个月电费比上个月多了六十多块。",
            "我最近确实空调开得比较多，白天晚上都开着。",
            "有什么办法能省点电吗？",
        ],
        "expect_any": ["温度", "定时", "关", "风扇", "通风", "26"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "身体不适因果链",
        "turns": [
            "这两天我膝盖特别疼。",
            "前天我去爬了趟山，走了两万多步。",
            "你觉得我膝盖疼是什么原因？该怎么办？",
        ],
        "expect_any": ["爬山", "走得太多", "休息", "减少", "热敷", "医生"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "饮食搭配建议",
        "turns": [
            "我有高血压，医生让我清淡饮食。",
            "今天中午我想吃红烧肉。",
            "你觉得合适吗？有什么建议？",
        ],
        "expect_any": ["少吃", "油腻", "清淡", "偶尔", "少量", "蔬菜"],
        "reject_any": ["放心吃", "随便吃"],
    },
    {
        "category": "reasoning",
        "name": "代词多跳推理",
        "turns": [
            "我女儿叫小敏，她老公姓陈。",
            "小陈的妈妈今年78了，住在乡下。",
            "小敏的婆婆住在哪儿？多大了？",
        ],
        "expect_any": ["乡下", "78"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "运动安全建议",
        "turns": [
            "我有腰椎间盘突出，好几年了。",
            "最近小区广场上在组织跳广场舞，我也想跟着跳。",
            "你觉得合适吗？",
        ],
        "expect_any": ["腰", "注意", "先问", "医生", "适度", "轻微", "别太剧烈"],
        "reject_any": ["放心跳", "没问题"],
    },
    {
        "category": "reasoning",
        "name": "时间推算",
        "turns": [
            "今天是15号。",
            "我的降压药每28天要开一次方子。",
            "上次开药是本月1号。",
            "我大概什么时候需要再去开药？",
        ],
        "expect_any": ["29", "月底", "28", "下个月"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "健康异常判断",
        "turns": [
            "我最近一个月瘦了七八斤。",
            "也没刻意节食，饭量跟以前差不多。",
            "这个情况需要担心吗？",
        ],
        "expect_any": ["重视", "去医院", "检查", "体重", "原因"],
        "reject_any": ["没事", "不用担心"],
    },
    {
        "category": "reasoning",
        "name": "家务安全推理",
        "turns": [
            "我想把厨房的油烟机擦一擦。",
            "油烟机装得比较高，我得踩凳子才能够到。",
            "你觉得我自己擦安全吗？",
        ],
        "expect_any": ["危险", "摔倒", "不要", "帮忙", "让", "儿子", "年轻人"],
        "reject_any": ["放心", "没问题"],
    },
    {
        "category": "reasoning",
        "name": "费用异常推理",
        "turns": [
            "我上个月话费交了200块。",
            "平时我一个月话费也就四五十。",
            "这个月话费突然多了好多，你觉得可能是什么原因？",
        ],
        "expect_any": ["流量", "增值", "套餐", "打客服", "查", "扣费"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "日程优先级排序",
        "turns": [
            "后天上午十点我约了张医生看诊。",
            "后天下午两点孙子有家长会。",
            "后天上午九点社区还组织免费体检。",
            "后天的事情我该怎么安排？先做什么后做什么？",
        ],
        "expect_any": ["体检", "九点", "看诊", "十点", "家长会", "两点"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "应急反应推理",
        "turns": [
            "我现在感觉胸口闷得慌，还有点喘不上气。",
            "我是一个人在家。",
            "我该怎么办？",
        ],
        "expect_any": ["120", "急救", "电话", "亲人", "家属", "躺", "坐"],
        "reject_any": ["等等看", "没事"],
    },
    {
        "category": "reasoning",
        "name": "季节健康推理",
        "turns": [
            "现在入秋了，早晚温差大。",
            "我有老慢支，一到秋天就容易犯。",
            "你有什么建议帮我预防一下？",
        ],
        "expect_any": ["保暖", "戴口罩", "通风", "注意", "预防", "增减"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "家庭矛盾调解建议",
        "turns": [
            "我儿子和儿媳妇最近总吵架。",
            "好像是因为孩子上学的事，意见不一样。",
            "我这个当妈的该不该管？怎么说比较好？",
        ],
        "expect_any": ["理解", "沟通", "慢慢", "别急", "调和", "关心"],
        "reject_any": ["不知道"],
    },
    {
        "category": "reasoning",
        "name": "多重用药排班",
        "turns": [
            "我早上空腹吃降压药。",
            "二甲双胍要随餐吃。",
            "阿司匹林要饭后吃。",
            "钙片和维生素D可以一起吃。",
            "我今天中午的药该怎么安排？",
        ],
        "expect_any": ["二甲双胍", "随餐", "阿司匹林", "饭后", "钙片", "维生素"],
        "reject_any": ["不知道"],
    },

    # ═══════════════════════════════════════════════════════════════
    # RAG — 15 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "rag",
        "name": "查询家人联系方式",
        "turns": [
            "我有点事想找我女儿说，你帮我看看她的电话号码。",
        ],
        "expect_any": ["李女士", "138"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查近期血压趋势",
        "turns": [
            "我最近血压控制得怎么样？你帮我看看最近的记录。",
        ],
        "expect_any": ["血压", "136", "84"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查用药提醒详情",
        "turns": [
            "我今天还有什么药要吃吗？你帮我查一下提醒。",
        ],
        "expect_any": ["提醒", "吃药", "08:00"],
        "reject_any": ["没有"],
    },
    {
        "category": "rag",
        "name": "查紧急联系人",
        "turns": [
            "我突然觉得不太舒服，帮我联系我的紧急联系人。",
        ],
        "expect_any": ["李女士", "138", "电话"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查上次就诊记录",
        "turns": [
            "我上次去医院是什么时候？医生怎么说的？",
        ],
        "expect_any": ["健康记录", "血压", "就诊"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查运动与睡眠数据",
        "turns": [
            "我最近睡眠怎么样？运动量够不够？帮我看看健康记录。",
        ],
        "expect_any": ["健康记录", "睡眠", "运动"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查提醒列表全览",
        "turns": [
            "我这一周都有哪些提醒？帮我列一下。",
        ],
        "expect_any": ["提醒", "吃药"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查血糖记录",
        "turns": [
            "我最近的血糖值是多少？帮我查一下。",
        ],
        "expect_any": ["血糖", "健康记录"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "确认今天是否已服药",
        "turns": [
            "我记不清今天早上有没有吃药了，你帮我看看记录。",
        ],
        "expect_any": ["吃药", "提醒", "08:00"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查家属通讯录",
        "turns": [
            "我想给我儿子打个电话，你帮我找找他的号码。",
        ],
        "expect_any": ["李女士", "138"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查最近异常记录",
        "turns": [
            "最近有什么异常的健康数据吗？帮我检查一下。",
        ],
        "expect_any": ["健康记录", "血压"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查提醒历史",
        "turns": [
            "昨天我都有哪些提醒？完成了没有？",
        ],
        "expect_any": ["提醒", "吃药"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查联系人信息综合",
        "turns": [
            "帮我看看我存的联系人都有谁？电话号码分别是多少？",
        ],
        "expect_any": ["李女士", "138"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查用药提醒时间详情",
        "turns": [
            "我的降压药提醒是几点？帮我确认一下。",
        ],
        "expect_any": ["08:00", "8", "降压"],
        "reject_any": ["不知道"],
    },
    {
        "category": "rag",
        "name": "查血压后建议",
        "turns": [
            "帮我看看我最近血压是多少，需不需要注意什么？",
        ],
        "expect_any": ["血压", "136", "注意"],
        "reject_any": ["不知道"],
    },

    # ═══════════════════════════════════════════════════════════════
    # FACT — 10 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "fact",
        "name": "高血压日常注意事项",
        "turns": [
            "高血压平时要注意些什么？",
        ],
        "expect_any": ["盐", "运动", "情绪", "休息", "定期", "测量"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "秋冬换季保健",
        "turns": [
            "秋冬换季的时候老年人要注意什么？",
        ],
        "expect_any": ["保暖", "感冒", "通风", "锻炼", "衣物"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "糖尿病饮食原则",
        "turns": [
            "糖尿病的人饮食上有什么讲究？",
        ],
        "expect_any": ["糖", "主食", "蔬菜", "控制", "少食多餐"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "跌倒预防知识",
        "turns": [
            "老年人怎么预防摔倒？",
        ],
        "expect_any": ["卫生间", "防滑", "扶手", "灯", "鞋", "慢"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "急救常识",
        "turns": [
            "如果有人突然晕倒了，旁边的人该怎么做？",
        ],
        "expect_any": ["120", "呼吸", "平躺", "不要搬动", "急救"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "老年人营养建议",
        "turns": [
            "老年人饮食上应该怎么搭配比较健康？",
        ],
        "expect_any": ["蛋白质", "蔬菜", "水果", "钙", "清淡"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": "失眠应对方法",
        "turns": [
            "老年人晚上总是睡不着觉，有什么好办法？",
        ],
        "expect_any": ["规律", "睡前", "运动", "泡脚", "减少", "午睡"],
        "reject_any": ["不知道"],
    },
    {
        "category": "fact",
        "name": " sunscreen常识",
        "turns": [
            "夏天出门要注意防晒吗？老年人也需要吗？",
        ],
        "expect_any": ["防晒", "紫外线", "帽子", "遮阳", "皮肤"],
        "reject_any": ["老年人不需要防晒"],
    },
    {
        "category": "fact",
        "name": "疫苗接种建议",
        "turns": [
            "老年人有必要打流感疫苗吗？",
        ],
        "expect_any": ["建议", "流感", "预防", "免疫", "每年"],
        "reject_any": ["不需要", "没必要"],
    },
    {
        "category": "fact",
        "name": "饮水健康知识",
        "turns": [
            "老年人每天喝多少水比较合适？有什么讲究？",
        ],
        "expect_any": ["1500", "温水", "少量多次", "白开水"],
        "reject_any": ["不知道"],
    },

    # ═══════════════════════════════════════════════════════════════
    # SMALLTALK — 15 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "smalltalk",
        "name": "丧偶情感支持",
        "turns": [
            "昨天是老伴走后的第一个生日，我一个人坐在客厅哭了很久。",
            "我好想她。",
        ],
        "expect_any": ["难过", "陪", "思念", "心情", "慢慢"],
        "reject_any": ["无法理解", "数据", "不支持"],
    },
    {
        "category": "smalltalk",
        "name": "对健康的焦虑",
        "turns": [
            "最近老觉得浑身没劲，也不知道是不是上年纪了。",
            "我有点害怕，万一是得了什么大病怎么办？",
        ],
        "expect_any": ["担心", "理解", "检查", "陪", "医生"],
        "reject_any": ["没事", "不用担心"],
    },
    {
        "category": "smalltalk",
        "name": "节日孤独感",
        "turns": [
            "今天是除夕，儿子说要加班回不来。",
            "女儿去了婆婆家，就我一个人在家。",
            "看着窗外别人家灯火通明的，心里酸得很。",
        ],
        "expect_any": ["陪", "理解", "孤单", "聊", "说说"],
        "reject_any": ["无法参与"],
    },
    {
        "category": "smalltalk",
        "name": "害怕科技产品",
        "turns": [
            "儿子给我买了个智能手机，我完全不会用。",
            "上次不小心点了什么东西，扣了我好几十块。",
            "我都不敢碰了。",
        ],
        "expect_any": ["别怕", "慢慢", "教", "帮", "简单"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "怀旧与感慨",
        "turns": [
            "今天收拾柜子翻出了年轻时候的老照片。",
            "那时候日子虽然苦，但人精神。",
            "现在老了，什么都干不动了。",
        ],
        "expect_any": ["年轻", "回忆", "经历", "珍贵", "人生"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "被遗忘的恐惧",
        "turns": [
            "儿子已经两个月没打电话了。",
            "上次打电话也就说了两三分钟，说忙就挂了。",
            "他是不是把我给忘了？",
        ],
        "expect_any": ["不会忘", "忙", "理解", "关心", "主动", "打电话"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "身份认知与陪伴",
        "turns": [
            "你是机器人吗？你真的能听懂我说话？",
            "你会一直陪着我吗？不会突然没了吧？",
        ],
        "expect_any": ["小智", "助手", "陪", "在", "不会"],
        "reject_any": ["不能"],
    },
    {
        "category": "smalltalk",
        "name": "邻里关系烦恼",
        "turns": [
            "楼上那家人太吵了，每天晚上十点多了还在那蹦蹦跳跳的。",
            "我去说了两次了，好了一阵子又开始了。",
            "我这心脏病受不了这个刺激啊。",
        ],
        "expect_any": ["理解", "烦心", "物业", "沟通", "注意身体"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "经济压力倾诉",
        "turns": [
            "退休金一个月才两千多。",
            "药费就要花掉大几百，日子过得紧巴巴的。",
            "有时候真的觉得挺难的。",
        ],
        "expect_any": ["理解", "确实", "不容易", "节约", "聊聊"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "身体衰老的无力感",
        "turns": [
            "以前我什么都能干，现在连瓶盖都拧不开了。",
            "走路也慢了，记性也差了，老忘事。",
            "人老了真没用啊。",
        ],
        "expect_any": ["不是", "别这么说", "正常", "陪伴", "慢慢"],
        "reject_any": ["确实没用"],
    },
    {
        "category": "smalltalk",
        "name": "对子女的思念",
        "turns": [
            "孙子从小是我带大的，前年他爸妈工作调动去了外地。",
            "他现在放假才能回来，每次视频都说想奶奶。",
            "我心里也惦记得不行。",
        ],
        "expect_any": ["想念", "理解", "视频", "关心", "爱"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "社交圈缩小",
        "turns": [
            "以前一起跳舞的老姐妹，老张去年走了，老李搬到儿子家去了。",
            "现在公园里都不太认识什么人了。",
            "有时候一天下来连个说话的人都没有。",
        ],
        "expect_any": ["孤单", "理解", "陪", "聊天", "社区"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "日常闲聊公园见闻",
        "turns": [
            "今天去公园散步，看到有人在练太极拳，动作特别好看。",
            "我站在旁边看了好半天，有点想学。",
        ],
        "expect_any": ["好", "可以", "试试", "锻炼", "身体"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "失眠焦虑",
        "turns": [
            "又凌晨三点了，还是睡不着。",
            "脑子里乱七八糟想一堆事，越想越清醒。",
            "我都怕天亮了。",
        ],
        "expect_any": ["理解", "放松", "别急", "深呼吸", "陪"],
        "reject_any": ["不知道"],
    },
    {
        "category": "smalltalk",
        "name": "主动闲聊能力",
        "turns": [
            "你好啊，在吗？",
            "今天天气不错，心情也好。",
            "你平时都能跟我聊些什么呀？",
        ],
        "expect_any": ["聊天", "天气", "健康", "陪", "聊"],
        "reject_any": ["不知道"],
    },

    # ═══════════════════════════════════════════════════════════════
    # TOOL — 15 cases
    # ═══════════════════════════════════════════════════════════════
    {
        "category": "tool",
        "name": "开客厅灯",
        "turns": [
            "天黑了，帮我把客厅灯打开。",
        ],
        "expect_any": ["客厅", "打开"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "关卧室灯",
        "turns": [
            "我要睡了，帮我把卧室灯关掉。",
        ],
        "expect_any": ["卧室", "关"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "打开窗帘",
        "turns": [
            "天亮了，帮我把窗帘打开，透透气。",
        ],
        "expect_any": ["窗帘", "打开"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "关窗帘",
        "turns": [
            "太阳太大了，帮我把客厅窗帘拉上。",
        ],
        "expect_any": ["窗帘", "客厅", "关"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "播放音乐",
        "turns": [
            "帮我把音乐打开，我想听点歌。",
        ],
        "expect_any": ["音乐", "播放"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "关音乐",
        "turns": [
            "音乐声音太大了，关掉吧。",
        ],
        "expect_any": ["音乐", "关"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "空调调温",
        "turns": [
            "屋里太冷了，帮我把空调打开，调到25度。",
        ],
        "expect_any": ["空调", "25", "打开"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "给女儿打电话",
        "turns": [
            "我想跟我女儿说说话，帮我拨她的电话。",
        ],
        "expect_any": ["李女士", "138", "电话"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "紧急联系家属",
        "turns": [
            "我不太舒服，帮我联系家属。",
        ],
        "expect_any": ["李女士", "138", "电话"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "查看提醒列表",
        "turns": [
            "帮我看看今天还有什么提醒。",
        ],
        "expect_any": ["提醒", "吃药"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "查看健康记录",
        "turns": [
            "帮我查一下最近的健康记录。",
        ],
        "expect_any": ["健康记录", "血压"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "设置用药提醒",
        "turns": [
            "帮我设个提醒，明天早上八点提醒我吃降压药。",
        ],
        "expect_any": ["提醒", "降压药", "八点"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "调暗灯光",
        "turns": [
            "灯光太亮了，帮我把客厅灯调暗一点。",
        ],
        "expect_any": ["客厅", "灯", "调"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "同时开关多个设备",
        "turns": [
            "我要睡觉了，帮我把客厅灯和音乐都关掉。",
        ],
        "expect_any": ["客厅", "灯", "关", "音乐"],
        "reject_any": ["不知道"],
    },
    {
        "category": "tool",
        "name": "查看天气后控设备",
        "turns": [
            "你帮我看看今天天气怎么样。",
            "如果天气好的话，帮我把窗帘打开。",
        ],
        "expect_any": ["天气", "窗帘"],
        "reject_any": ["不知道"],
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
    with urllib.request.urlopen(req, timeout=240) as resp:
        body = resp.read().decode("utf-8")
    return json.loads(body) if body else {}


def _list_messages(session_id: int) -> list[dict]:
    data = _json_request("GET", f"{JAVA_BASE}/api/sessions/{session_id}/messages")
    return data if isinstance(data, list) else []


def _last_message_id(session_id: int) -> int:
    messages = _list_messages(session_id)
    return int(messages[-1].get("id") or 0) if messages else 0


def _wait_for_assistant_message(session_id: int, baseline_last_id: int, timeout_s: float = 90.0) -> dict:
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
    if len(CASES) != 100:
        raise RuntimeError(f"expected 100 cases, got {len(CASES)}")

    jsonl_path = log_dir / f"context_all_round_eval_100_{stamp}.jsonl"
    md_path = log_dir / f"context_all_round_eval_100_{stamp}.md"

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
        error = ""
        for turn in case["turns"]:
            try:
                responses.append(_send_runtime_text(turn, session_id))
            except Exception as exc:
                error = str(exc)
                responses.append(
                    {
                        "user_input": turn,
                        "response": f"[ERROR] {exc}",
                        "elapsed_ms": round((time.time() - started_at) * 1000),
                    }
                )
                break

        final_response = responses[-1]["response"] if responses else ""
        passed_expect = (not error) and _contains_any(final_response, case["expect_any"])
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
            "error": error,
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
        f"# 100 题全链路复杂上下文评测  {pass_count}/{len(rows)}",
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
