"""结构化输出模式（--refined）单元测试。

覆盖：题材判定 / 可判定字段抽取 / 结构化渲染 / 精简回退 / 声明措辞 / 文件名后缀。
不联网，纯本地。
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402
from url_extract import structured as st  # noqa: E402

TRANSCRIPT = (
    "有没有发现，有些瘦子能推、能拉，甚至能稳住一个比他壮得多的人都挪不动的东西？"
    "靠的不是肌肉，是等长训练，靠静止保持来训练。"
    "第一个保持动作：俯卧撑最低点。身体下放，直到胸口离地约一拳，然后停住。"
    "要训练这个动作，做4组20到30秒的保持，每组之间休息1分钟。"
    "太难？改成跪姿。最常见的错误是什么？让臀部塌下去。"
    "第二个动作：深度分腿蹲。每条腿20到30秒，做4轮。"
    "第三个保持动作：拼尽全力去推或拉一个动不了的物体，这叫克服式等长训练。"
    "不要慢慢加力，要从零瞬间加到全力，然后保持全力输出3到5秒。这是一次，做5次。"
    "第四个保持动作：空实体保持。20到30秒，做4轮。"
    "第五个保持动作：靠墙倒立。先从10秒开始，逐步练到能做4组20到30秒的保持。"
    "45秒后，手臂开始发抖。"
    "第六个保持动作：L字支撑。先从5到10秒开始，慢慢练到20秒。"
    "周一：俯卧撑底部保持、分腿蹲保持以及L字支撑，每个动作4轮，每组20到30秒。"
    "周二：休息。周三：力量日，做克服式等长推拉，做5次全力重复。"
    "周四：休息。周五：重复周一的训练。"
    "不到15秒，每次保持都从跪姿开始；15到30秒，你大约在平均水平；30到60秒，算很强了。"
    "等长保持能替代负重吗？不能完全替代，但可以叠加在你现有的训练之上。"
    "这会让我变得太壮吗？不会很快，最初几周大部分力量来自神经系统。"
    "为什么我的肌肉会抖？这很正常，说明你快到极限了。"
    "一条安全规则：发力时呼气，千万别憋气；如果关节疼而不只是灼烧感就立刻停止；"
    "如果你未满18岁跳过全力推。如果你已经有高血压，开始前请先咨询医生。"
    "一项涵盖26项研究的综述发现，静止保持能练出实打实的力量。"
    "Oranchuk 等人 (2019)（《斯堪的纳维亚体育医学与科学杂志》）指出拉伸位保持最能促进增肌。"
)

TUTORIAL_TEXT = (
    "这份教程教你如何配置开发环境。第一步，安装依赖；第二步，修改配置文件；"
    "第三步，启动服务。常见的错误是端口被占用。建议按步骤练习，每天练一遍。"
)

RESEARCH_TEXT = (
    "这项研究综述了运动干预对血压的影响。样本量为 270 项试验。"
    "数据显示，等长训练降低静息血压的效果最为显著。机制可能是血管内皮功能改善。"
    "但样本有限，存在争议，不能推广到所有人群。"
)


def _data(text=TRANSCRIPT, **kw):
    d = {
        "source": "bilibili",
        "title": "测试视频",
        "url": "https://www.bilibili.com/video/BV1TEST/",
        "owner": {"name": "测试UP"},
        "pubdate": "2026-01-01 12:00:00",
        "duration_sec": 600,
        "subtitle": {"available": True, "lan": "中文（官方字幕）", "full_text": text},
        "tags": ["健身"],
        "version": "2.9.0",
    }
    d.update(kw)
    return d


# ============================================================
# 题材判定
# ============================================================

def test_detect_sports():
    p = st.detect_profile(TRANSCRIPT)
    assert p["domain"] == "sports"
    assert p["label"] == "运动 / 健身"
    assert 0 < p["confidence"] <= 1


def test_detect_tutorial():
    p = st.detect_profile(TUTORIAL_TEXT)
    assert p["domain"] == "tutorial"


def test_detect_research():
    p = st.detect_profile(RESEARCH_TEXT)
    assert p["domain"] == "research"


def test_detect_none_for_empty():
    assert st.detect_profile("")["domain"] is None
    assert st.detect_profile("今天天气不错")["domain"] is None


# ============================================================
# 可判定字段抽取
# ============================================================

def test_extract_actions():
    acts = st.extract_actions(TRANSCRIPT)
    names = [a["name"] for a in acts]
    assert "俯卧撑最低点" in names
    assert "L字支撑" in names
    assert len(acts) >= 6


def test_extract_doses_prefers_compound():
    doses = st.extract_doses(TRANSCRIPT, require_cue=False)
    raws = [d["raw"] for d in doses]
    assert "4组20到30秒" in raws
    # 覆盖剔除：4组20到30秒 内部的小表达式不应重复出现
    assert "20到30秒" not in raws


def test_extract_doses_require_cue_filters_timeline():
    """'10秒后手臂开始发抖' 这类时间线不是剂量，应被 require_cue 过滤。"""
    loose = [d["raw"] for d in st.extract_doses(TRANSCRIPT, require_cue=False)]
    strict = [d["raw"] for d in st.extract_doses(TRANSCRIPT, require_cue=True)]
    assert "45秒" in loose
    assert "45秒" not in strict


def test_extract_weekly_plan():
    plan = st.extract_weekly_plan(TRANSCRIPT)
    days = [p["day"] for p in plan]
    assert "周一" in days and "周三" in days and "周五" in days


def test_extract_levels():
    lv = st.extract_levels(TRANSCRIPT)
    joined = " ".join(x["threshold"] for x in lv)
    assert "不到15秒" in joined
    assert "30到60秒" in joined


def test_extract_faq():
    faq = st.extract_faq(TRANSCRIPT)
    qs = " ".join(f["question"] for f in faq)
    assert "能替代负重吗" in qs
    assert any(f["answer"] for f in faq)


def test_extract_safety():
    items = st.extract_safety(TRANSCRIPT)
    joined = " ".join(items)
    assert "咨询医生" in joined or "憋气" in joined


def test_extract_refs():
    refs = st.extract_refs(TRANSCRIPT)
    assert any(r["year"] == "2019" for r in refs)
    assert any("斯堪的纳维亚" in r["journal"] for r in refs)


# ============================================================
# 骨架与渲染
# ============================================================

def test_build_skeleton_sections_by_domain():
    sk = st.build_skeleton(_data())
    titles = [s["title"] for s in sk["sections"]]
    assert "关键动作与剂量" in titles
    assert "周计划" in titles
    assert "自测与评估标准" in titles
    assert all(s["kind"] == "narrative" or s["kind"] for s in sk["sections"])


def _assert_no_verbatim_block(md: str, transcript: str, window: int = 150):
    """硬规则：最终文档不得整块搬运转写——任意 window 长度的连续原文片段都不得出现。"""
    for i in range(0, max(1, len(transcript) - window)):
        if transcript[i:i + window] in md:
            raise AssertionError(
                "结构化输出包含 %d 字连续原文，第 %d 字起：%r" % (window, i, transcript[i:i + 40]))


def test_render_markdown_has_declaration_and_no_full_transcript():
    md = st.render_structured_markdown(_data())
    assert "重要声明" in md
    assert "学术测试版" in md
    # 不得整块搬运转写
    _assert_no_verbatim_block(md, TRANSCRIPT)
    assert "靠的不是肌肉，是等长训练，靠静止保持来训练" not in md


def test_render_markdown_contains_deterministic_fields():
    md = st.render_structured_markdown(_data())
    assert "4组20到30秒" in md
    assert "周一" in md
    assert "2026-01-01" in md


def test_render_markdown_asr_declaration():
    d = _data(subtitle={"available": True,
                        "lan": "中文（AI 语音识别 ASR 转写 · 非 UP 主上传的官方字幕）",
                        "full_text": TRANSCRIPT})
    md = st.render_structured_markdown(d)
    assert "AI 语音识别（ASR）" in md
    assert "社区中相同或相似标题" not in md


def test_render_markdown_official_subtitle_declaration():
    md = st.render_structured_markdown(_data())
    assert "官方字幕" in md
    assert "AI 语音识别（ASR）" not in md


def test_narrative_slots_have_todo_and_anchors():
    md = st.render_structured_markdown(_data())
    assert "TODO(结构化叙述)" in md
    assert "原文锚点" in md


# ============================================================
# 与 extract.py 集成
# ============================================================

def test_refined_flag_renders_structured():
    d = _data()
    d["refined"] = True
    md = extract._build_markdown_content(d)
    assert "关键动作与剂量" in md
    assert "重要声明" in md
    _assert_no_verbatim_block(md, TRANSCRIPT)
    assert "靠的不是肌肉，是等长训练" not in md


def test_refined_fallback_to_concise_for_unknown_topic():
    d = _data(text="今天我们去了一趟海边，天气很好，拍了很多照片。", title="vlog")
    d["refined"] = True
    md = extract._build_markdown_content(d)
    # 题材未命中 → 回退精简模式（保留正文），并记录 fallback
    assert d.get("structured", {}).get("fallback") is True
    assert "完整转录" in md


def test_concise_mode_still_works():
    d = _data()
    md = extract._build_markdown_content(d, concise=True)
    assert "完整转录" in md
    assert "重要声明" in md


def test_full_mode_has_overview_table():
    md = extract._build_markdown_content(_data())
    assert "视频概览" in md


def test_local_sink_uses_refined_suffix(tmp_path):
    d = _data()
    d["refined"] = True
    sink = extract.LocalMarkdownSink(str(tmp_path))
    assert sink.upload(d, "https://example.com")
    files = list(tmp_path.glob("*.md"))
    assert len(files) == 1
    assert files[0].name.endswith("_精炼.md")


def test_local_sink_concise_suffix_unchanged(tmp_path):
    d = _data()
    d["concise"] = True
    sink = extract.LocalMarkdownSink(str(tmp_path))
    assert sink.upload(d, "https://example.com")
    files = list(tmp_path.glob("*.md"))
    assert files[0].name.endswith("_精简.md")
