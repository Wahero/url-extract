"""结构化输出模式（--refined）：脚本抽取可判定字段，Agent 根据骨架补写叙述。

设计要点（v2.9.0）
----------------
* 题材覆盖：运动/健身、教学/技能、科研/论文三类；判定依据标题、简介、标签、转写正文。
* 混合策略（C 案）：脚本负责**可判定字段**（剂量、动作、周计划、评估阈值、FAQ、
  安全提示、文献引用），模型只负责**叙述部分**（定位、结论、原理、进展等）。
  每个叙述段给出「原文锚点」，降低模型脱离原文发挥的风险。
* 硬规则：
  1. 最终 Markdown **不得包含完整转写全文**；
  2. **不产生转写留档文件**（转写只作为工作态留在 result.json 的 structured.transcript）；
  3. 末尾「重要声明」必须保留，且不得套用与实际来源不符的措辞。
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

TEMPLATES_DIR = Path(__file__).parent / "templates"

# --------------------------------------------------------------------------
# 题材判定
# --------------------------------------------------------------------------

PROFILE_KEYWORDS = {
    "review": [
        "评测", "测评", "实测", "跑分", "显卡", "显存", "帧率", "硬件", "装机",
        "性价比", "对比", "开箱", "二手", "保修", "驱动", "散热器", "电源",
        "主板", "处理器", "生产力", "算力", "带宽", "渲染", "剪辑", "游戏",
        "值得买", "值不值", "参数", "benchmark", "fps", "gpu", "cpu",
    ],
    "sports": [
        "训练", "健身", "动作", "组数", "保持", "等长", "俯卧撑", "深蹲", "硬拉",
        "拉伸", "柔韧", "核心", "引体向上", "卧推", "哑铃", "杠铃", "自重",
        "热身", "肌肉", "肌腱", "力量", "耐力", "增肌", "减脂", "跑步", "跳跃",
        "瑜伽", "普拉提", "壶铃", "平板支撑", "波比跳", "组", "秒", "轮",
    ],
    "tutorial": [
        "教程", "教学", "步骤", "怎么做", "如何", "技巧", "入门", "演示", "练习",
        "课程", "讲解", "操作", "手把手", "小白", "零基础", "指南", "攻略",
        "安装", "配置", "设置", "使用", "实操", "注意事项",
    ],
    "research": [
        "研究", "论文", "综述", "实验", "数据", "期刊", "荟萃", "样本", "显著",
        "机制", "证据", "假说", "统计", "对照", "结论是", "文献", "meta",
        "study", "trial", "review", "journal",
    ],
}

# 运动题材的强特征词：命中才算真在讲训练，避免「动作 / 保持 / 核心 / 组 / 秒」这类泛词
# 把内容运营类内容误判成运动（2026-12-15 修复）
SPORTS_STRONG = (
    "俯卧撑", "深蹲", "硬拉", "弓步", "静蹲", "平板支撑", "引体向上", "卧推", "哑铃", "杠铃",
    "壶铃", "波比跳", "L字支撑", "分腿蹲", "靠墙倒立", "等长", "拉伸", "热身", "柔韧",
    "股四头", "腘绳", "臀中肌", "臀大肌", "腹直肌", "腹斜肌", "髋", "膝", "踝", "弹力带",
    "组数", "每组", "呼气", "吸气", "憋气", "抗阻", "大腿", "小腿", "跟练", "徒手",
)
# 内容运营 / 创作类负向词：这类内容常出现「动作 / 保持 / 核心 / 训练」等词，
# 但它不是训练教程，应归到教学（tutorial）而不是运动
CONTENT_NEGATIVE = (
    "涨粉", "粉丝", "账号", "运营", "文案", "口播", "选题", "素材", "爆款", "钩子",
    "脚本", "剪辑", "变现", "副业", "博主", "短视频", "流量", "日更", "直播", "标题",
    "拍摄", "人设", "起号", "对标", "创作者", "自媒体", "排版", "模板", "灵感",
)

PROFILE_LABELS = {
    "review": "评测 / 硬件",
    "sports": "运动 / 健身",
    "tutorial": "教学 / 技能",
    "research": "科研 / 论文",
}

# 各题材的章节骨架：(key, 标题, 体裁)
#   体裁 narrative → 模型写；其余体裁由脚本按抽取结果生成
SECTION_SPECS = {
    "review": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("platform", "评测对象与测试平台", "platform"),
        ("keydata", "关键性能数据", "narrative"),
        ("pros", "优势与亮点", "narrative"),
        ("cons", "短板与局限", "narrative"),
        ("fit", "适合谁 / 不适合谁", "narrative"),
        ("caveats", "注意事项与避坑", "narrative"),
        ("faq", "常见疑问", "faq"),
        ("refs", "参考依据", "refs"),
        ("rights", "原片出处与版权", "rights"),
    ],
    "sports": [
        ("positioning", "视频定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("mechanism", "核心原理", "narrative"),
        ("actions", "关键动作与剂量", "actions"),
        ("method", "训练法则", "narrative"),
        ("plan", "周计划", "plan"),
        ("progress", "预期进展", "narrative"),
        ("levels", "自测与评估标准", "levels"),
        ("faq", "常见疑问", "faq"),
        ("safety", "安全提示", "safety"),
        ("refs", "研究依据", "refs"),
        ("rights", "原片出处与版权", "rights"),
    ],
    "tutorial": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("steps", "步骤要点", "steps"),
        ("keypoints", "操作要领与常见错误", "keypoints"),
        ("plan", "练习计划", "plan"),
        ("levels", "掌握程度评估", "levels"),
        ("faq", "常见疑问", "faq"),
        ("safety", "注意事项", "safety"),
        ("refs", "参考依据", "refs"),
        ("rights", "原出处与版权", "rights"),
    ],
    "research": [
        ("positioning", "研究定位", "narrative"),
        ("conclusion", "核心结论", "narrative"),
        ("question", "研究问题与背景", "narrative"),
        ("findings", "关键发现", "findings"),
        ("method", "方法与数据", "narrative"),
        ("evidence", "证据强度与出处", "refs"),
        ("limits", "局限与争议", "narrative"),
        ("faq", "常见疑问", "faq"),
        ("rights", "原出处与版权", "rights"),
    ],
    "generic": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("points", "内容要点", "narrative"),
        ("faq", "常见疑问", "faq"),
        ("refs", "参考依据", "refs"),
        ("rights", "原出处与版权", "rights"),
    ],
}

# 叙述位提示：按题材分开，避免串模板
# 精简版章节骨架（--sections brief，默认）：只留最关键的 4–6 节
# 需要 12 节完整结构时用 --sections full
SECTION_SPECS_BRIEF = {
    "review": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("keydata", "关键性能数据", "narrative"),
        ("caveats", "注意事项与避坑", "narrative"),
        ("rights", "原片出处与版权", "rights"),
    ],
    "sports": [
        ("positioning", "视频定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("actions", "关键动作与剂量", "actions"),
        ("safety", "安全提示", "safety"),
        ("rights", "原片出处与版权", "rights"),
    ],
    "tutorial": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("steps", "步骤要点", "steps"),
        ("safety", "注意事项", "safety"),
        ("rights", "原出处与版权", "rights"),
    ],
    "research": [
        ("positioning", "研究定位", "narrative"),
        ("conclusion", "核心结论", "narrative"),
        ("findings", "关键发现", "findings"),
        ("rights", "原片出处与版权", "rights"),
    ],
    "generic": [
        ("positioning", "内容定位", "narrative"),
        ("conclusion", "一句话结论", "narrative"),
        ("points", "内容要点", "narrative"),
        ("rights", "原出处与版权", "rights"),
    ],
}

NARRATIVE_HINTS = {
    "review": {
        "positioning": "用 2–3 句说明这次评测测的是什么产品、测哪几个维度（游戏 / 生产力 / AI 等）、结论倾向",
        "conclusion": "用 1 句给出最核心的取舍结论（引用原文关键词，不要引入原文没有的说法）",
        "keydata": "用 Markdown 表格列出关键跑分与实测数据，每行注明该数字的出处（视频画面 / 同源文本 / 官方规格 / 第三方跑分库）",
        "pros": "用 3–6 条要点列出被验证的优势，每条附原文关键词",
        "cons": "用 3–6 条要点列出被验证的短板与适用边界，每条附原文关键词",
        "fit": "分两组写：适合谁 / 不适合谁，各自给判断依据",
        "caveats": "列出购买 / 使用前的硬性前提、验卡要点与时效性风险（价格、保修、驱动），有争议处标注「未确认」",
    },
    "sports": {
        "positioning": "用 2–3 句说明这条内容讲的是什么训练体系、适合谁看",
        "conclusion": "用 1 句给出最核心的结论（引用原文关键词，不要引入原文没有的说法）",
        "mechanism": "用 3–6 条要点解释「为什么有效」的机制，每条附原文关键词",
        "method": "提炼可执行的训练原则（强度、频率、进阶方式），写成 2–5 条",
        "progress": "说明阶段与时间预期（多久见效、各阶段会看到什么变化）",
    },
    "tutorial": {
        "positioning": "用 2–3 句说明这份教程教什么、适合什么基础的人",
        "conclusion": "用 1 句给出最关键的结论或效果",
        "points": "把正文拆成 4–8 条要点，每条是一个完整的信息单元",
    },
    "research": {
        "positioning": "用 2–3 句说明这项研究/综述讲的是什么问题、结论是什么",
        "conclusion": "用 1 句给出核心结论（附原文关键数据）",
        "question": "交代研究问题、被研究对象与背景设定",
        "method": "交代实验/研究方法、样本与主要指标",
        "limits": "说明方法的局限、适用边界与争议点",
    },
    "generic": {
        "positioning": "用 2–3 句说明这份内容讲的是什么",
        "conclusion": "用 1 句给出最核心的结论",
        "points": "把正文拆成 4–8 条要点",
    },
}

# 叙述位锚点关键词：按题材分开
ANCHOR_KEYWORDS = {
    "review": {
        "positioning": ("这次", "本期", "评测", "测试", "实测", "性价比"),
        "conclusion": ("所以", "结论", "性价比", "值得", "值不值", "建议"),
        "keydata": ("分", "帧", "跑分", "得分", "成绩", "速度", "带宽"),
        "pros": ("优势", "强", "不错", "亮点", "支持", "能跑"),
        "cons": ("短板", "缺点", "不支持", "拉胯", "坑", "不划算", "别"),
        "fit": ("适合", "不建议", "别买", "值不值", "如果"),
        "caveats": ("注意", "别", "避坑", "保修", "二手", "验", "驱动"),
    },
    "sports": {
        "positioning": ("这就是", "本期", "这期", "核心", "所谓", "专门", "第一个"),
        "conclusion": ("所以", "这就是", "关键", "重点", "真正", "力量"),
        "mechanism": ("因为", "原因", "研究", "综述", "神经", "力量", "适应", "证据", "角度"),
        "method": ("原则", "规则", "方法", "强度", "频率", "每周", "轮", "不要", "避免"),
        "progress": ("最初几周", "个月", "适应", "变化", "进步", "见效", "预期", "会"),
    },
    "tutorial": {
        "positioning": ("这就是", "今天", "本期", "核心", "专门"),
        "conclusion": ("所以", "这就是", "关键", "重点"),
        "points": ("首先", "其次", "然后", "最后", "第一", "第二", "第三"),
    },
    "research": {
        "positioning": ("研究", "综述", "问题", "目的", "我们"),
        "conclusion": ("结论", "发现", "结果", "表明", "所以"),
        "question": ("研究", "问题", "目的", "假设", "背景"),
        "method": ("方法", "样本", "实验", "试验", "荟萃", "分析"),
        "limits": ("局限", "不足", "争议", "不一定", "不能", "未必", "样本"),
    },
    "generic": {
        "positioning": ("这就是", "今天", "本期", "核心"),
        "conclusion": ("所以", "这就是", "关键", "重点"),
        "points": ("首先", "其次", "然后", "最后", "第一", "第二"),
    },
}


def split_sentences(text: str) -> list:
    """按中英文句末标点切句，保留标点。"""
    if not text:
        return []
    parts = re.split(r"(?<=[。！？!?；;])|\n+", text)
    return [p.strip() for p in parts if p and p.strip()]


# 强特征词：命中即基本可确定题材（用于避免「游戏」「数据」这类泛词的误判）
REVIEW_STRONG = ("显卡", "显存", "跑分", "装机", "硬件", "帧率", "评测", "实测", "测评")


def detect_profile(text: str) -> dict:
    """判定题材：评测/硬件 / 运动 / 教学 / 科研。命中过少返回 domain=None。"""
    if not text:
        return {"domain": None, "label": "", "confidence": 0.0, "keywords": []}
    low = text.lower()
    scores = {}
    hits = {}
    for domain, kws in PROFILE_KEYWORDS.items():
        found = []
        for kw in kws:
            c = low.count(kw.lower())
            if c:
                found.append((kw, c))
        hits[domain] = found
        # 同一关键词重复出现不重复加权（避免标题堆词刷分）
        scores[domain] = sum(min(c, 2) for _, c in found)
    # 强特征加权：评测题材的判定不能被「游戏 / 数据」这类泛词带偏
    strong = sum(1 for kw in REVIEW_STRONG if kw in text)
    if strong:
        scores["review"] = scores.get("review", 0) + strong * 3
    # 运动同样需要强特征，否则内容运营类教程会被「动作 / 核心 / 训练」带偏
    sports_strong = sum(1 for kw in SPORTS_STRONG if kw in text)
    if sports_strong:
        scores["sports"] = scores.get("sports", 0) + sports_strong * 3
    # 内容运营类负向词：判给教学题材，并压制运动分
    negative = sum(1 for kw in CONTENT_NEGATIVE if kw in text)
    if negative:
        scores["tutorial"] = scores.get("tutorial", 0) + negative * 2
        scores["sports"] = max(0, scores.get("sports", 0) - negative * 2)
    domain = max(scores, key=lambda k: scores[k])
    if scores[domain] < 3:
        return {"domain": None, "label": "", "confidence": 0.0,
                "keywords": sorted({k for k, _ in hits[domain]}, key=len, reverse=True)[:8]}
    total = sum(scores.values()) or 1
    confidence = scores[domain] / total
    # 运动题材置信度不足且教学题材有分 → 改判教学（避免非运动内容套运动骨架）
    if domain == "sports" and confidence < 0.45 and scores.get("tutorial", 0) > 0:
        domain = "tutorial"
        confidence = scores["tutorial"] / total
    return {
        "domain": domain,
        "label": PROFILE_LABELS[domain],
        "confidence": round(confidence, 3),
        "keywords": sorted({k for k, _ in hits[domain]}, key=len, reverse=True)[:8],
    }


# --------------------------------------------------------------------------
# 可判定字段抽取
# --------------------------------------------------------------------------

# 分数值：阿拉伯数字或常见中文数字（字幕常写「四组」「二十秒」）
NUM = r"(?:\d+|[一二两三四五六七八九十]+)"

# 体裁优先级：越高越像「剂量」
DOSE_PATTERNS = [
    ("组×秒", rf"{NUM}\s*组[^。；;]{{0,12}}?{NUM}\s*(?:到|至|~|-|–)\s*{NUM}\s*秒", 5),
    ("轮×秒", rf"{NUM}\s*轮[^。；;]{{0,12}}?{NUM}\s*(?:到|至|~|-|–)\s*{NUM}\s*秒", 5),
    ("组数", rf"{NUM}\s*组", 3),
    ("轮次", rf"{NUM}\s*轮", 3),
    ("次数", rf"{NUM}\s*次", 3),
    ("频率", rf"每周\s*{NUM}(?:\s*(?:到|至|-|–)\s*{NUM})?\s*次", 4),
    ("时长区间", rf"{NUM}\s*(?:到|至|~|-|–)\s*{NUM}\s*秒", 3),
    ("秒数", rf"{NUM}\s*秒", 1),
    ("时长", rf"{NUM}\s*分钟", 1),
    # 数字前不得紧邻另一数字（否则 "100个" 会被截成 "0个"）
    ("个数", r"(?<![0-9])[0-9]+\s*个", 2),
    ("天数", r"(?<![0-9])[0-9一二两三四五六七八九十]\s*天", 2),
]
DOSE_PRIORITY = {k: p for k, _, p in DOSE_PATTERNS}
DOSE_CUES = ("组", "轮", "次", "每", "保持", "练", "做", "重复", "频率",
             "每天", "每周", "其中", "另外", "一次")

WEEKDAY_RE = re.compile(r"周([一二三四五六日天])([：:、,，]?\s*)([^。；;\n]{2,140})")
ACTION_RE = re.compile(
    r"第([一二三四五六七八九十\d]+)个(?:保持)?动作(?:是|[：:])[ ]*([^。；;\n，,、（）()]{2,18})"
    r"|第([一二三四五六七八九十\d]+)个(?:保持)?动作[ \t]*[：:是]?[ \t]*\n?[ \t]*([^\n。；;，,、（）()]{2,18})"
    r"|动作\s*([一二三四五六七八九十\d])(?:是|[：:])[ ]*([^。；;\n，,、（）()]{2,18})"
)
LEVEL_WORDS = ("不到", "少于", "低于", "超过", "高于", "以上", "以下", "介于")
CITE_RE = re.compile(r"([A-Z][A-Za-z&.\u4e00-\u9fff'\- ]{1,28}?)\s*(?:等人)?\s*[（(](\d{4})[）)]")
# 另一种常见写法：作者 + 年份 + (PubMed 编号)，如 "Haapasalo 2000 (10962345)"
CITE_PMID_RE = re.compile(r"([A-Z][A-Za-z&.'\-]*(?:\s+[A-Za-z&.'\-]+){0,3})\s+(\d{4})\s*[（(](\d{5,8})[）)]")
JOURNAL_RE = re.compile(r"《([^》]{2,40})》")
TRIAL_RE = re.compile(r"涵盖\s*(\d{1,4})\s*项(研究综述|研究|试验)")
SAFETY_WORDS = ("咨询医生", "立刻停止", "停止", "未满", "疼痛", "关节疼", "憋气",
                 "高血压", "安全规则", "受伤", "风险", "不要憋气", "不适", "警示", "呼气")
SAFETY_CONTINUATIONS = ("就", "千万", "开始前", "跳过", "所有动作", "如果", "另外", "不要", "而")
QUESTION_STARTS = ("为什么", "能不能", "是不是", "可不可以", "会不会", "怎么", "如何",
                   "多少", "多久", "哪个", "要不要", "有什么", "什么", "能", "会", "该", "吗")
LEVEL_CONTEXT_WORDS = ("平均水平", "很强", "算强", "挑战")
MAX_FAQ = 8
FAQ_BAD_PREFIXES = ("有人", "那我们", "然后", "第二步", "第三步", "就是", "而且", "最后")
MAX_ACTION_SEGMENT = 700  # 动作段落只取前 N 字，避免把后面的问答/周计划算进来


def extract_actions(text: str) -> list:
    """抽取「第 N 个动作：名称」式标题，返回 [{index, name, pos}]。"""
    out = []
    for m in ACTION_RE.finditer(text or ""):
        idx = m.group(1) or m.group(3) or m.group(5)
        name = (m.group(2) or m.group(4) or m.group(6) or "").strip()
        if not name:
            continue
        # 字幕常写成「第三个保持动作 / 拼尽全力… / 这叫克服式等长训练」，
        # 取真正的名称而不是动作描述。
        if name.startswith(("拼尽全力", "推或拉")):
            tail = text[m.end():m.end() + 120]
            labeled = re.search(r"这叫([^\n。；;，,、（）()]{2,18})", tail)
            if labeled:
                name = labeled.group(1)
        out.append({"index": idx, "name": name, "pos": m.start()})
    seen = set()
    uniq = []
    for a in out:
        key = (a["index"], a["name"])
        if key in seen:
            continue
        seen.add(key)
        uniq.append(a)
    return uniq


def extract_doses(text: str, require_cue: bool = True) -> list:
    """抽取剂量表达。

    require_cue=True 时只保留出现在「组/轮/次/每/保持/练/做」语境中的剂量，
    用于训练卡场景（避免把「10秒后手臂开始发抖」这类时间线当成剂量）。
    """
    out = []
    text = text or ""
    for kind, pat, _prio in DOSE_PATTERNS:
        for m in re.finditer(pat, text):
            raw = m.group(0).strip()
            sents = [s for s in split_sentences(text) if raw in s]
            sent = sents[0] if sents else ""
            if require_cue and not any(any(c in s for c in DOSE_CUES) for s in sents):
                continue
            start = max(0, m.start() - 24)
            end = min(len(text), m.end() + 16)
            ctx = text[start:end].replace("\n", " ").strip()
            out.append({"kind": kind, "raw": raw, "context": ctx, "sent": sent,
                        "pos": m.start()})
    # 去重 + 覆盖剔除（已选中的大表达式会吞掉其内部的小表达式）
    out.sort(key=lambda d: (-DOSE_PRIORITY.get(d["kind"], 0), d["pos"]))
    kept = []
    for d in out:
        if any(d["raw"] in k["raw"] for k in kept):
            continue
        kept.append(d)
    return kept


def extract_weekly_plan(text: str) -> list:
    """抽取周计划：周一 / 周三 … 返回 [{day, content}]。"""
    out = []
    for m in WEEKDAY_RE.finditer(text or ""):
        day = "周" + m.group(1)
        content = m.group(3).strip()
        if content:
            out.append({"day": day, "content": content})
    return out


def extract_levels(text: str) -> list:
    """抽取评估阈值（秒/分钟 + 比较词），返回 [{threshold, context}]。"""
    out = []
    seen = set()
    # 阈值判定用更粗的句子（不按「；」断开），否则
    # 「不到15秒；15到30秒；30到60秒」会被切成三句而丢掉后两个阈值
    coarse = [s.strip() for s in re.split(r"(?<=[。！？!?])|\n+", text or "") if s.strip()]
    for idx, sent in enumerate(coarse):
        # 只有当这句本身带比较词（不到/超过/…），或附近有「平均水平/很强」等
        # 评估语境时，句中的区间才可能是「评估阈值」；否则「做 4 组 20 到 30 秒」
        # 这类剂量区间会被误收。
        sent_has_cmp = any(w in sent for w in LEVEL_WORDS)
        nearby = sent + " " + " ".join(coarse[idx + 1:idx + 3])
        has_level_hint = any(w in nearby for w in LEVEL_CONTEXT_WORDS)
        clauses = [x.strip() for x in re.split(r"[，,、；;]", sent) if x.strip()]
        for ci, c in enumerate(clauses):
            if not c or not re.search(rf"{NUM}\s*(?:秒|分钟|次|个)", c):
                continue
            has_cmp = any(w in c for w in LEVEL_WORDS)
            is_range = bool(re.search(rf"{NUM}\s*(?:到|至|~|-|–)\s*{NUM}", c))
            if not (has_cmp or (is_range and (sent_has_cmp or has_level_hint))):
                continue
            threshold_match = re.search(
                rf"(?:(?:不到|少于|低于|超过|高于)\s*)?{NUM}\s*"
                rf"(?:(?:到|至|~|-|–)\s*{NUM})?\s*(?:秒|分钟|次|个)",
                c,
            )
            threshold = threshold_match.group(0).strip() if threshold_match else c
            if threshold in seen:
                continue
            seen.add(threshold)
            # 上下文取该阈值后面紧跟的建议；没有就取下一两行，避免只重复阈值本身。
            advice = "，".join(clauses[ci + 1:ci + 3])
            if not advice and idx + 1 < len(coarse):
                advice = "，".join(coarse[idx + 1:idx + 3])
            out.append({"threshold": threshold, "context": advice or sent.strip()[:80]})
    return out


def extract_safety(text: str) -> list:
    """抽取并合并相邻的安全 / 风险提示，返回 3–6 组可读条目。"""
    sents = split_sentences(text or "")
    groups = []
    i = 0
    while i < len(sents):
        sent = sents[i]
        if not any(w in sent for w in SAFETY_WORDS):
            i += 1
            continue
        group = [sent]
        j = i + 1
        # 字幕常把一条规则拆成多行：如果下一行仍是安全句，或以「就/千万/开始前…」
        # 开头，就并入同一组，避免产出「如果关节疼」「就立刻停止」这类碎片。
        while j < len(sents) and j <= i + 3:
            nxt = sents[j]
            if any(w in nxt for w in SAFETY_WORDS) or nxt.startswith(SAFETY_CONTINUATIONS):
                group.append(nxt)
                j += 1
                continue
            break
        merged = "，".join(x.strip("，。；; ") for x in group if x.strip())
        if merged and not re.fullmatch(r"(判断|三条)?\s*安全规则[：:，,。]?", merged):
            groups.append(merged)
        i = j
    # 去重并限制条数，保留顺序
    out = []
    seen = set()
    for g in groups:
        # 「判断三条安全规则」是标题，不是一条可执行提示
        if re.match(r"^(?:判断)?\s*(?:三条)?\s*安全规则", g):
            continue
        key = re.sub(r"[\s，,。；;：:]+", "", g)[:40]
        if key in seen:
            continue
        seen.add(key)
        out.append(g)
        if len(out) >= 6:
            break
    # 去掉已被更长条目覆盖的碎片
    out = [g for g in out if not any(g != h and g in h for h in out)]
    # 把「呼气 / 憋气」相关提示合并成一组，避免同一呼吸规则出现两次
    breath = [g for g in out if any(w in g for w in ("呼气", "憋气"))]
    if len(breath) > 1:
        first_idx = out.index(breath[0])
        out = [g for g in out if g not in breath]
        out.insert(first_idx, "；".join(breath))
    return out[:6]


def extract_refs(text: str) -> list:
    """抽取文献引用：作者+年份、期刊名、综述规模。"""
    out = []
    for sent in split_sentences(text or ""):
        cites = CITE_RE.findall(sent)
        pmids = CITE_PMID_RE.findall(sent)
        journals = JOURNAL_RE.findall(sent)
        trials = TRIAL_RE.findall(sent)
        if not (cites or pmids or journals or trials):
            continue
        # 只有《书名/影片名》而无作者、年份或研究规模的行，通常是影片标题或栏目名，
        # 不是可核对的文献引用。
        if journals and not (cites or pmids or trials):
            continue
        if pmids and not cites:
            # 一句话里可能列了多篇文献（PubMed 编号清单），逐篇成条
            for a_name, a_year, a_pmid in pmids:
                out.append({
                    "author": a_name.strip(),
                    "year": a_year,
                    "journal": "",
                    "note": "PubMed %s" % a_pmid,
                    "context": sent.strip(),
                })
            continue
        author = cites[0][0].strip() if cites else ""
        year = cites[0][1] if cites else ""
        journal = journals[0] if journals else ""
        note = ""
        if trials:
            note = "涵盖 %s 项%s" % (trials[0][0], trials[0][1])
        out.append({
            "author": author,
            "year": year,
            "journal": journal,
            "note": note,
            "context": sent.strip(),
        })
    # 同一研究规模常在字幕与简介各出现一次：有作者条目时，去掉只有
    # 「涵盖 N 项研究」的重复行。
    has_authored = any(r["author"] for r in out)
    deduped = []
    seen_keys = set()
    for r in out:
        if has_authored and not r["author"] and r["note"]:
            continue
        key = (r["author"], r["year"], r["journal"], r["note"])
        if key in seen_keys:
            continue
        seen_keys.add(key)
        deduped.append(r)
    return deduped


def _is_question_sentence(text: str) -> bool:
    """自动字幕常省略问号；用句尾语气词与常见疑问开头兜底。"""
    s = (text or "").strip()
    if not s:
        return False
    if re.search(r"[?？]", s):
        return True
    if s.endswith(("吗", "呢", "多久", "多少", "怎么办")):
        return True
    if s.endswith("么") and not s.endswith(("什么", "怎么", "这么", "那么", "多么", "要么")):
        return True
    return s.startswith(("为什么", "怎么", "如何", "能不能", "是不是",
                         "可不可以", "会不会", "要不要", "有什么", "什么"))


def extract_faq(text: str) -> list:
    """抽取问答对：短问句 + 其后的回答句；去重并限制条数。"""
    sents = split_sentences(text or "")
    out = []
    seen = set()
    for i, s in enumerate(sents):
        q = s.strip()
        # 常见字幕/简介会加「常见疑问解答：」前缀
        q = re.sub(r"^(?:常见疑问(?:解答)?|常见问题|Q|问)\s*[：:]\s*", "", q)
        if not q or not _is_question_sentence(q):
            continue
        if len(q) > 30:
            continue
        if ("，" in q or "," in q) and len(q) > 24:
            continue
        if "：" in q or ":" in q:
            continue
        if q.startswith(FAQ_BAD_PREFIXES):
            continue
        key = re.sub(r"[\s?？!！。.，,；;：:、]+", "", q)
        if key in seen:
            continue
        answer_parts = []
        cur = 0
        for nxt in sents[i + 1:]:
            if cur >= 200:
                break
            # 遇到下一个真问题就停（但答案太短时继续，允许「轻度的保持？当然。」这类反问）
            if _is_question_sentence(nxt) and len(nxt) >= 8 and cur >= 30:
                break
            answer_parts.append(nxt)
            cur += len(nxt)
        answer = "".join(answer_parts).strip()[:140]
        # 如果截到的「答案」本身还是问句，说明原文没有直接回答，不能硬凑。
        if answer and _is_question_sentence(answer):
            answer = ""
        seen.add(key)
        out.append({"question": q, "answer": answer})
        if len(out) >= MAX_FAQ:
            break
    return out


def pick_anchors(text: str, keywords, limit: int = 4) -> list:
    """挑出含关键词的句子作为原文锚点（供模型写叙述时引用）。"""
    if not keywords:
        return []
    out = []
    for sent in split_sentences(text or ""):
        if len(sent) > 120:
            continue
        if any(k in sent for k in keywords):
            out.append(sent)
            if len(out) >= limit:
                break
    return out


def segment_by_actions(text: str, actions: list) -> list:
    """按动作标题把正文切成段，返回 [{name, segment}]（段落长度封顶）。"""
    if not actions:
        return []
    segs = []
    for i, a in enumerate(actions):
        start = a["pos"]
        end = actions[i + 1]["pos"] if i + 1 < len(actions) else len(text)
        segs.append({"name": a["name"], "segment": text[start:min(end, start + MAX_ACTION_SEGMENT)]})
    return segs


# --------------------------------------------------------------------------
# 骨架构建
# --------------------------------------------------------------------------

def _subtitle_full_text(data: dict) -> str:
    """Return subtitle text only when it is actually available."""
    sub = data.get("subtitle") or {}
    if not isinstance(sub, dict):
        return ""
    value = sub.get("full_text")
    return value.strip() if isinstance(value, str) and value.strip() else ""


def collect_text(data: dict) -> str:
    """Collect primary text for topic detection and field extraction.

    When a subtitle/transcript exists, it is the primary content; the short
    description is only a fallback. Mixing both duplicates outline sentences and
    breaks position-based action segmentation.
    """
    parts = []
    for key in ("title", "full_name"):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v)
    subtitle_text = _subtitle_full_text(data)
    if subtitle_text:
        parts.append(subtitle_text)
    else:
        for key in ("desc", "description", "content_markdown", "transcript"):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                parts.append(v)
    tags = data.get("tags") or []
    if isinstance(tags, list):
        parts.append(" ".join(str(t) for t in tags))
    return "\n".join(parts)


def collect_body_text(data: dict) -> str:
    """Collect body text for FAQ extraction; prefer subtitle over description."""
    parts = []
    subtitle_text = _subtitle_full_text(data)
    if subtitle_text:
        parts.append(subtitle_text)
    else:
        for key in ("desc", "description", "content_markdown", "transcript"):
            v = data.get(key)
            if isinstance(v, str) and v.strip():
                parts.append(v)
    tags = data.get("tags") or []
    if isinstance(tags, list):
        parts.append(" ".join(str(t) for t in tags))
    return "\n".join(parts)


def build_skeleton(data: dict, brief: bool = False) -> dict:
    """构建结构化骨架：题材判定 + 可判定字段 + 待写叙述位。

    brief=True → 只给精简版章节（4–6 节），用于默认交付；
    brief=False → 完整 12 节结构，需要细节时显式索取。
    """
    text = collect_text(data)
    profile = detect_profile(text)
    domain = profile.get("domain") or "generic"
    # 字幕里通常只有「涵盖 26 项研究」，作者与期刊在简介里；仅对文献抽取追加简介。
    refs_text = text
    desc = data.get("desc") or data.get("description") or ""
    if _subtitle_full_text(data) and isinstance(desc, str) and desc.strip():
        refs_text = text + "\n" + desc
    doses = extract_doses(text, require_cue=False)
    if domain in ("tutorial", "research"):
        # 教學/科研裡的「398 個文件」「3 天」不是訓練劑量，避免污染步驟要點。
        doses = [d for d in doses if d["kind"] not in ("个数", "天数")]
    # 提示詞候選（v2.16.0）：讓 agent 能「判斷到有提示詞就自動匹配」
    try:
        from . import promptdoc as _pd_mod
        prompt_candidates = _pd_mod.detect_prompt_candidates(text, limit=12)
    except Exception:
        prompt_candidates = []
    fields = {
        "actions": extract_actions(text),
        "doses": doses,
        "weekly_plan": extract_weekly_plan(text),
        "levels": extract_levels(text),
        "faq": extract_faq(collect_body_text(data)),
        "safety": extract_safety(text),
        "refs": extract_refs(refs_text),
        "prompts": prompt_candidates,
    }
    specs = (SECTION_SPECS_BRIEF if brief else SECTION_SPECS).get(domain, SECTION_SPECS["generic"])
    hints = NARRATIVE_HINTS.get(domain, NARRATIVE_HINTS["generic"])
    sections = []
    for key, title, kind in specs:
        sections.append({
            "key": key,
            "title": title,
            "kind": kind,
            "hint": hints.get(key, ""),
        })
    # 网页来源（公众号文章等）不是视频，首节标题不要写「视频定位」
    if str(data.get("source", "")) == "webpage":
        for sec in sections:
            if sec["title"] == "视频定位":
                sec["title"] = "内容定位"
    return {
        "profile": profile,
        "domain": domain,
        "fields": fields,
        "sections": sections,
        "brief": bool(brief),
        "transcript": text,
        "desc": data.get("desc", "") or "",
    }


# --------------------------------------------------------------------------
# 渲染
# --------------------------------------------------------------------------

def _md_table(headers, rows) -> str:
    if not rows:
        return ""
    out = ["| " + " | ".join(headers) + " |",
           "|" + "|".join([" --- "] * len(headers)) + "|"]
    for r in rows:
        cells = [str(c).replace("\n", " ").replace("|", "／") for c in r]
        out.append("| " + " | ".join(cells) + " |")
    return "\n".join(out)


ERROR_PATTERNS = ("最常见的错误是", "常见的错误是", "常见错误是", "错误是",
                "不要", "别让", "塌", "上浮", "失败", "容易受伤")
PROGRESS_PATTERNS = ("太难", "太简单", "进阶", "降阶", "做不到", "入门版本", "入门版",
                     "简单版本", "改成", "改为", "退阶", "先从", "起步")


def _pick_by_priority(sents, patterns, skip_questions=True):
    """按模式优先级（列表顺序即优先级）挑第一条匹配句。"""
    for pat in patterns:
        for s in sents:
            if pat in s and (not skip_questions or not re.search(r"[?？]$", s)):
                return s
    return ""


def _clean_action_doses(doses):
    """Remove session durations and non-dose fragments from an action row."""
    filtered = []
    for d in doses:
        raw = d.get("raw", "")
        compact = raw.replace(" ", "")
        # 「15 分钟」通常是整堂课时长，不是单个动作剂量
        if d.get("kind") == "时长" and "分钟" in raw:
            digits = re.search(r"\d+", raw)
            if digits and int(digits.group()) >= 10:
                continue
        # 「到第十秒/到20秒」是动作过程描述，不是处方
        if compact in ("十秒", "10秒") and "到第" in d.get("context", ""):
            continue
        filtered.append(d)
    # 同组已有「五次/5次」等真实次数时，去掉提示语里的「一次」
    non_single = [
        d for d in filtered
        if not (d.get("kind") == "次数" and d.get("raw", "").replace(" ", "") in ("一次", "1次"))
    ]
    if non_single:
        filtered = non_single
    # 去重，保留顺序
    out = []
    seen = set()
    for d in filtered:
        key = d.get("raw", "")
        if key in seen:
            continue
        seen.add(key)
        out.append(d)
    return out


def _render_actions(skeleton) -> str:
    text = skeleton.get("transcript", "")
    actions = skeleton["fields"]["actions"]
    segs = segment_by_actions(text, actions)
    rows = []
    all_sents = split_sentences(text)
    for seg in segs:
        sents = split_sentences(seg["segment"])
        doses = extract_doses(seg["segment"], require_cue=True)
        if not doses:
            # 回溯全片：剂量常写在「周计划」段而非动作演示段里
            for s in all_sents:
                if seg["name"] in s:
                    doses += extract_doses(s, require_cue=True)
        doses = _clean_action_doses(doses)
        dose_txt = "；".join(d["raw"] for d in doses[:3]) or "（原文未给出明确剂量）"
        # 动作标题本身（"动作二：侧向跳。"）信息量太低，跳过
        long_sents = [s for s in sents if len(s) >= 12] or sents
        key = next((s for s in long_sents
                    if any(w in s for w in ("关键", "要点", "提示", "注意", "正确", "发力",
                                           "落地", "同时", "背", "蹲", "撑", "推", "跳"))), "")
        if not key and sents:
            key = sents[0]
        err = _pick_by_priority(long_sents, ERROR_PATTERNS)
        if err == key:
            err = ""
        prog = _pick_by_priority(long_sents, PROGRESS_PATTERNS)
        if not prog:
            # 「太难？改成跪姿。」这类以问号结尾的难度提示也要收
            prog = next((s for s in sents
                         if re.search(r"[?？]$", s) and any(w in s for w in ("太难", "太简单"))), "")
        extra = " / ".join(x for x in [err, prog] if x)[:110]
        rows.append([seg["name"], dose_txt, key[:80], extra or "—"])
    if not rows:
        doses = skeleton["fields"]["doses"]
        if not doses:
            return ""
        rows = [[d["kind"], d["raw"], d["context"][:80], "—"] for d in doses[:12]]
    return _md_table(["动作 / 主题", "剂量 / 参数", "关键提示（原文摘录）", "常见错误 / 进阶降阶（原文摘录）"], rows)


PLAN_WORDS = ("每周", "每天", "每次训练", "分成", "早上", "晚上", "安排", "计划", "训练日")
LEVEL_HINT_WORDS = ("跳距", "身高", "测试", "自测", "水平", "等级", "意味着", "评分", "分级")


def _render_plan(skeleton) -> str:
    plan = skeleton["fields"]["weekly_plan"]
    if plan:
        return _md_table(["时间", "安排（原文摘录）"], [[p["day"], p["content"][:120]] for p in plan])
    # 兜底：没有「周一/周三」式周计划时，抓取含计划词的原句
    picks = []
    for s in split_sentences(skeleton.get("transcript", "")):
        if len(s) > 120:
            continue
        if any(w in s for w in PLAN_WORDS) and any(w in s for w in ("训练", "跳跃", "跳", "做")):
            if s not in picks:
                picks.append(s)
    if not picks:
        return ""
    return "\n".join(f"- {s}" for s in picks[:6])


def _render_levels(skeleton) -> str:
    levels = skeleton["fields"]["levels"]
    if levels:
        rows = [[lv["threshold"][:40], lv["context"][:70]] for lv in levels[:8]]
        # 上下文只作定位用，截断到 70 字以免整段原文进文档
        return _md_table(["阈值 / 标准（原文摘录）", "对应建议（原文摘录）"], rows)
    # 兜底：没有阈值形式时，抓取含分级/测试词的原句
    picks = []
    for s in split_sentences(skeleton.get("transcript", "")):
        if len(s) > 120:
            continue
        if any(w in s for w in LEVEL_HINT_WORDS):
            if s not in picks:
                picks.append(s)
    if not picks:
        return ""
    # 含「身高/跳距」的分级句优先
    picks.sort(key=lambda s: 0 if ("身高" in s or "跳距" in s) else 1)
    return "\n".join(f"- {s}" for s in picks[:6])


def _render_faq(skeleton) -> str:
    faq = skeleton["fields"]["faq"]
    if not faq:
        return ""
    out = []
    for item in faq[:6]:
        q = item["question"].strip()
        a = item["answer"].strip()
        out.append(f"**{q}**")
        out.append("")
        out.append(a if a else "（原文未给出直接回答）")
        out.append("")
    return "\n".join(out).strip()


def _render_safety(skeleton) -> str:
    items = skeleton["fields"]["safety"]
    if not items:
        return ""
    return "\n".join(f"- {s[:120]}" for s in items[:8])


def _render_refs(skeleton) -> str:
    refs = skeleton["fields"]["refs"]
    if not refs:
        return ""
    rows = []
    for r in refs[:20]:
        who = " ".join(x for x in [r["author"], r["year"]] if x) or "（原文未署名）"
        where = r["journal"] or "—"
        what = r["note"] or r["context"][:70]
        rows.append([who, where, what])
    return _md_table(["作者 / 年份", "出处", "结论摘要（原文摘录）"], rows)


def _render_keypoints(skeleton) -> str:
    doses = skeleton["fields"]["doses"]
    if not doses:
        return ""
    rows = [[d["kind"], d["raw"], d["context"][:80]] for d in doses[:12]]
    return _md_table(["类别", "参数", "原文上下文"], rows)


def _render_findings(skeleton) -> str:
    refs = skeleton["fields"]["refs"]
    if not refs:
        return ""
    return "\n".join(f"- {r['context'][:120]}" for r in refs[:8])


def _render_platform(skeleton) -> str:
    """评测平台：从视频简介的「硬件清单」行解析成表格（确定性字段）。"""
    desc = skeleton.get("desc", "") or ""
    rows = []
    for line in desc.splitlines():
        line = line.strip()
        if not line:
            continue
        for sep in ("：", ":"):
            if sep in line:
                k, v = line.split(sep, 1)
                k, v = k.strip(), v.strip()
                if k and v:
                    rows.append((k, v))
                break
    if not rows:
        return ""
    out = ["| 项目 | 配置 |", "|------|------|"]
    for k, v in rows:
        out.append(f"| {k} | {v} |")
    return "\n".join(out)


def _render_narrative(key, skeleton) -> str:
    """叙述位：给出待写提示 + 原文锚点（模型据此撰写，最终不留锚点块）。"""
    domain = skeleton.get("domain", "generic")
    hint = NARRATIVE_HINTS.get(domain, NARRATIVE_HINTS["generic"]).get(key, "")
    anchors = pick_anchors(
        skeleton.get("transcript", ""),
        ANCHOR_KEYWORDS.get(domain, {}).get(key, ()),
        limit=4,
    )
    out = [f"<!-- TODO(结构化叙述): {hint or '用 2–4 句概括这一节'} -->"]
    if anchors:
        out.append("")
        out.append("**原文锚点（写完此节后请删除本块）：**")
        for a in anchors:
            out.append(f"- {a}")
    return "\n".join(out)


def _rights_body(data: dict) -> str:
    """Source-aware provenance/copyright block; non-video sources get no video wording."""
    url = data.get("url", "")
    source = data.get("source", "")
    lines = []
    if url:
        lines.append(f"- **原始链接**：{url}")
    if source == "github":
        lines.append("- **版权与授权**：仓库内容及代码版权归原作者所有；使用、修改与分发请遵守该仓库的 LICENSE。")
        lines.append("- **使用范围**：本文档仅为个人学习与参考，不构成安全、合规或维护状况保证。")
    elif source == "webpage":
        lines.append("- **版权**：原文及相关素材版权归原作者与原站点所有；本文档仅为个人学习与私人参考。")
        lines.append("- **引用**：如需引用，请回到原文核对措辞与上下文。")
    else:
        lines.append("- **版权**：原作内容与演示画面的著作权归原作者与原频道所有；本文档仅为个人学习与私人参考。")
        lines.append("- **搬运 / 译制**：若为译制或搬运版本而原版链接未经核实，须标注「未确认」，不得臆测链接。")
    return "\n".join(lines)


def build_sections(skeleton: dict) -> list:
    """把骨架变成最终章节列表（每节 {title, body}）。"""
    out = []
    for sec in skeleton["sections"]:
        kind = sec["kind"]
        if kind == "narrative":
            body = _render_narrative(sec["key"], skeleton)
        elif kind == "actions":
            body = _render_actions(skeleton)
        elif kind == "plan":
            body = _render_plan(skeleton)
        elif kind == "levels":
            body = _render_levels(skeleton)
        elif kind == "faq":
            body = _render_faq(skeleton)
        elif kind == "safety":
            body = _render_safety(skeleton)
        elif kind == "refs":
            body = _render_refs(skeleton)
        elif kind in ("steps", "keypoints"):
            body = _render_keypoints(skeleton)
        elif kind == "findings":
            body = _render_findings(skeleton)
        elif kind == "platform":
            body = _render_platform(skeleton)
        else:
            body = ""
        out.append({"title": sec["title"], "body": body, "kind": kind})
    return out


def _is_asr(data: dict) -> bool:
    sub = data.get("subtitle") or {}
    if not isinstance(sub, dict):
        sub = {}
    hay = " ".join(str(sub.get(k, "")) for k in ("lan", "note", "source"))
    return (
        "ASR" in hay.upper()
        or "语音识别" in hay
        or "语音轉寫" in hay
        or bool(data.get("asr_backend"))
    )


def _header_lines(data: dict, skeleton: dict) -> list:
    """Build source-aware metadata lines; non-video sources must not get video fields."""
    owner = data.get("owner") or {}
    owner_name = owner.get("name", "") if isinstance(owner, dict) else ""
    duration_sec = int(data.get("duration_sec", 0) or 0)
    source = data.get("source", "")
    video_sources = {"bilibili", "youtube", "xiaohongshu", "douyin", "weishi"}
    source_labels = {
        "bilibili": "B站视频",
        "youtube": "YouTube 视频",
        "xiaohongshu": "小红书视频",
        "douyin": "抖音视频",
        "weishi": "微视视频",
        "github": "GitHub 仓库",
        "webpage": "网页",
    }
    lines = []
    src_line = f"来源：{source_labels.get(source, source or '未知')}"
    if source == "github" and data.get("full_name"):
        src_line += f" · 仓库：{data['full_name']}"
    if source == "webpage" and data.get("domain"):
        src_line += f" · 域名：{data['domain']}"
    if owner_name:
        owner_label = "UP主" if source == "bilibili" else "频道" if source == "youtube" else "作者"
        src_line += f" · {owner_label}：{owner_name}"
    lines.append(src_line)
    if data.get("url"):
        lines.append(f"原始链接：{data['url']}")
    published = data.get("pubdate") or data.get("published") or ""
    if published:
        lines.append(f"发布时间：{published}" + ("（北京时间）" if source in video_sources else ""))
    if source in video_sources and duration_sec > 0:
        lines.append(f"视频时长：{duration_sec // 60}分{duration_sec % 60}秒")
    profile = skeleton.get("profile", {})
    if profile.get("label"):
        kw = profile.get("keywords") or []
        line = f"结构化题材：{profile['label']}"
        if kw:
            line += f"（关键词：{'、'.join(kw)}）"
        lines.append(line)
    sub = data.get("subtitle") or {}
    if not isinstance(sub, dict):
        sub = {}
    if source in video_sources:
        if sub.get("available") and not _is_asr(data):
            lines.append(f"字幕来源：{sub.get('lan') or '官方字幕'}")
        elif _is_asr(data):
            lines.append("内容依据：音轨 AI 语音识别（ASR）转写")
        else:
            lines.append("内容依据：未取得可用字幕或转写")
    return lines


def _structured_disclaimer(data: dict) -> str:
    """Keep the disclaimer specific to the source and what was actually extracted."""
    version = data.get("version", "")
    prefix = f"本文档由 url-extract v{version}（学术测试版）生成。"
    source = data.get("source", "")
    subtitle = data.get("subtitle") or {}
    if not isinstance(subtitle, dict):
        subtitle = {}
    video_sources = {"bilibili", "youtube", "xiaohongshu", "douyin", "weishi"}

    if source == "github":
        return prefix + "内容依据仓库元数据与 README 自动整理；这不是完整的代码、安全性或维护状况审查，重要信息请核对仓库原文。"
    if source == "webpage":
        return prefix + "内容依据可擷取的网页正文整理；正文可能不完整或随页面更新，重要信息请回到原文核对。"
    if source in video_sources:
        if _is_asr(data):
            return prefix + "内容依据音轨 AI 语音识别（ASR）转写整理，可能有用字或数字误识，且未必涵盖画面信息。"
        if subtitle.get("available"):
            return prefix + "内容依据可取得的字幕整理，未独立核实字幕中的事实，且可能未涵盖画面信息。"
        return prefix + "未取得可用字幕或转写；若有外部资料补充，并非视频原声逐字内容。"
    return prefix + "内容依据可取得的来源资料自动整理；重要信息请对照原始内容核实。"


def _verification_line(data: dict) -> str:
    source = data.get("source", "")
    if source == "github":
        return "如需正式参考，请核对仓库原文、授权及实际运行结果。"
    if source == "webpage":
        return "如需正式参考，请对照原始网页及其引用资料。"
    if source in {"bilibili", "youtube", "xiaohongshu", "douyin", "weishi"}:
        return "如需正式参考、引用或决策，请务必对照原始视频核实。"
    return "如需正式参考、引用或决策，请务必对照原始来源核实。"


def render_structured_markdown(data: dict, skeleton: dict = None) -> str:
    """渲染结构化 Markdown（草案：确定字段已填好，叙述位留 TODO 标记）。"""
    skeleton = skeleton or build_skeleton(data)
    sections = build_sections(skeleton)
    for s in sections:
        if s.get("kind") == "rights":
            s["body"] = _rights_body(data)
    import jinja2
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(str(TEMPLATES_DIR)),
        trim_blocks=True, lstrip_blocks=True, keep_trailing_newline=True,
    )
    tpl = env.get_template("structured.md.j2")
    ctx = {
        "title": data.get("title", "") or data.get("full_name", "") or "未命名",
        "header_lines": _header_lines(data, skeleton),
        "version": data.get("version", ""),
        "disclaimer": _structured_disclaimer(data),
        "verification_line": _verification_line(data),
        "sections": sections,
    }
    return tpl.render(**ctx)


def skeleton_to_json(skeleton: dict) -> str:
    return json.dumps(skeleton, ensure_ascii=False, indent=2)


def _main(argv=None) -> int:
    import argparse
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure:
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (AttributeError, ValueError):
                pass
    ap = argparse.ArgumentParser(description="结构化骨架工具：读 result.json，输出骨架或结构化 Markdown")
    ap.add_argument("result", help="extract.py --output 产生的 result.json 路径")
    ap.add_argument("--markdown", action="store_true", help="输出结构化 Markdown（默认输出骨架 JSON）")
    args = ap.parse_args(argv)
    data = json.loads(Path(args.result).read_text(encoding="utf-8"))
    if args.markdown:
        print(render_structured_markdown(data))
    else:
        print(skeleton_to_json(build_skeleton(data)))
    return 0


if __name__ == "__main__":
    raise SystemExit(_main())
