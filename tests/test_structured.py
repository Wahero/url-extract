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


def test_trial_count_is_not_split_into_single_digits():
    refs = st.extract_refs("一项涵盖26项研究的综述发现，静止保持能练出力量。")
    assert any(r["note"] == "涵盖 26 项研究" for r in refs)
    assert all(r["note"] != "涵盖 2 项6" for r in refs)


# ============================================================
# 字幕优先与字幕式表述
# ============================================================

def test_collect_text_prefers_subtitle_over_description():
    data = _data(desc="简介里的旧提纲，不应重复进入骨架。")
    text = st.collect_text(data)
    assert "简介里的旧提纲" not in text
    assert "俯卧撑最低点" in text


def test_collect_body_text_prefers_subtitle_for_faq():
    data = _data(desc="能替代吗？会变太壮吗？")
    body = st.collect_body_text(data)
    assert "能替代吗" not in body
    assert "等长保持能替代负重吗" in body


def test_extract_actions_from_subtitle_lines():
    text = (
        "第一个保持动作\n俯卧撑最低点\n"
        "第二个动作深度分腿蹲\n"
        "第三个保持动作\n拼尽全力去推或拉一个动不了的物体\n这叫克服式等长训练\n"
        "第六个保持动作\nL字支撑\n"
    )
    names = [a["name"] for a in st.extract_actions(text)]
    assert "俯卧撑最低点" in names
    assert "深度分腿蹲" in names
    assert "克服式等长训练" in names
    assert "L字支撑" in names


def test_extract_doses_supports_chinese_numerals():
    doses = st.extract_doses("做四组20~30秒的保持，每组之间休息一分钟。", require_cue=True)
    assert any("四组20~30秒" in d["raw"] for d in doses)
    doses = st.extract_doses("每条腿20~30秒做四轮。", require_cue=True)
    assert any(d["raw"] == "四轮" for d in doses)


def test_extract_weekly_plan_from_subtitle_lines():
    plan = st.extract_weekly_plan(
        "周一俯卧撑底部保持\n周二休息\n周三力量日\n周四休息\n周五重复周一的训练\n"
    )
    days = [p["day"] for p in plan]
    assert days == ["周一", "周二", "周三", "周四", "周五"]
    assert plan[0]["content"] == "俯卧撑底部保持"


def test_extract_faq_without_question_marks():
    faq = st.extract_faq(
        "等长保持能替代负重吗\n不能完全替代\n"
        "可以每天练吗\n轻度可以，高强度每周3到4次\n"
    )
    qs = [f["question"] for f in faq]
    assert "等长保持能替代负重吗" in qs
    assert "可以每天练吗" in qs
    assert any("不能完全替代" in f["answer"] for f in faq)


def test_extract_faq_does_not_treat_statement_with_shenme_as_question():
    faq = st.extract_faq("最后我会告诉你这个时间意味着什么\n做四组20到30秒\n")
    assert faq == []


def test_extract_faq_deduplicates_and_caps():
    text = "\n".join([f"问题{i}吗\n回答{i}" for i in range(1, 13)] + ["问题1吗\n回答1"])
    faq = st.extract_faq(text)
    assert len(faq) <= st.MAX_FAQ
    assert len({f["question"] for f in faq}) == len(faq)


def test_extract_levels_uses_nearby_context_and_clean_threshold():
    levels = st.extract_levels(
        "计时不到15秒\n每次保持都从跪姿开始\n"
        "再逐步提升15~30秒\n你大约在平均水平\n"
        "30~60秒算很强了\n那就背上背包\n"
        "每条腿20~30秒做四轮\n背个背包来增加难度\n"
    )
    thresholds = [lv["threshold"] for lv in levels]
    assert "不到15秒" in thresholds
    assert "15~30秒" in thresholds
    assert "30~60秒" in thresholds
    assert "每条腿20~30秒做四轮" not in thresholds


def test_extract_safety_merges_adjacent_fragments():
    items = st.extract_safety(
        "发力时呼气\n千万别憋气\n如果关节疼\n就立刻停止\n"
        "另外如果你未满18岁\n跳过全力推\n所有动作都保持中等强度\n"
    )
    joined = " ".join(items)
    assert 1 <= len(items) <= 6
    assert "呼气" in joined and "憋气" in joined
    assert "关节疼" in joined and "立刻停止" in joined
    assert "未满18岁" in joined and "跳过全力推" in joined
    assert not any(x.strip() == "就立刻停止" for x in items)


def test_clean_action_doses_removes_session_and_single_rep():
    doses = [
        {"kind": "时长", "raw": "15 分钟", "context": "每次约15分钟"},
        {"kind": "次数", "raw": "一次", "context": "这是一次"},
        {"kind": "次数", "raw": "五次", "context": "做五次"},
        {"kind": "秒数", "raw": "十秒", "context": "到第十秒"},
        {"kind": "组×秒", "raw": "四组20~30秒", "context": "做四组20~30秒"},
    ]
    cleaned = st._clean_action_doses(doses)
    raws = [d["raw"] for d in cleaned]
    assert "15 分钟" not in raws
    assert "一次" not in raws
    assert "十秒" not in raws
    assert "五次" in raws
    assert "四组20~30秒" in raws


def test_tutorial_doses_exclude_file_counts():
    data = {
        "source": "bilibili",
        "title": "如何清理仓库文档",
        "desc": "第一步盘点 398 个文件，删除 309 个文档，再跑 CI 和 lint。",
        "subtitle": {"available": False},
        "tags": ["教程", "安装", "配置"],
    }
    sk = st.build_skeleton(data)
    assert sk["domain"] == "tutorial"
    assert all(d["raw"] not in ("398 个", "309 个") for d in sk["fields"]["doses"])


def test_faq_skips_narrative_leadins():
    faq = st.extract_faq("有人用完之后呢\n说效果很好\n那我们怎么样去清理呢\n先盘点\n")
    assert all(not f["question"].startswith(("有人", "那我们")) for f in faq)


def test_extract_levels_from_subtitle_lines():
    levels = st.extract_levels("计时不到15秒\n15到30秒\n30到60秒\n坚持超过一分钟\n")
    joined = " ".join(lv["threshold"] for lv in levels)
    assert "不到15秒" in joined
    assert "超过一分钟" in joined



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


def test_non_video_structured_header_has_no_video_metadata_or_disclaimer():
    data = {
        "source": "github",
        "full_name": "example/research-guide",
        "title": "研究指南",
        "url": "https://github.com/example/research-guide",
        "description": "一份科研方法指南，包含研究设计与数据分析步骤。",
        "content_markdown": "研究方法与数据分析的说明。",
        "version": "2.10.0",
    }
    md = st.render_structured_markdown(data)
    assert "GitHub 仓库" in md
    assert "视频时长" not in md
    assert "字幕来源" not in md
    assert "视频无字幕" not in md
    assert "仓库：example/research-guide" in md
    assert "原频道" not in md
    assert "演示画面" not in md
    assert "LICENSE" in md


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
    final_md = tmp_path / "final.md"
    final_md.write_text("# 已完成的精炼摘要\n\n## 一句话结论\n内容已核对。", encoding="utf-8")
    sink = extract.LocalMarkdownSink(str(tmp_path))
    assert sink.upload(d, "https://example.com", str(final_md))
    files = [p for p in tmp_path.glob("*.md") if p.name != "final.md"]
    assert len(files) == 1
    assert files[0].name.endswith("_精炼.md")


def test_local_sink_rejects_refined_draft(tmp_path):
    d = _data()
    d["refined"] = True
    sink = extract.LocalMarkdownSink(str(tmp_path))
    assert not sink.upload(d, "https://example.com")
    assert list(tmp_path.glob("*.md")) == []


def test_final_markdown_validator_rejects_structured_placeholders():
    try:
        extract._validate_final_markdown("## 摘要\n\n<!-- TODO(结构化叙述): 补写 -->")
    except ValueError as exc:
        assert "unfinished structured draft" in str(exc)
    else:
        raise AssertionError("unfinished structured draft should be rejected")


def test_ima_raw_refuses_generated_structured_draft(monkeypatch):
    class FakeIma:
        uploaded = False

        def find_kb_by_name(self, _name):
            return {"id": "test-kb"}

        def upload_markdown_to_kb(self, *_args):
            self.uploaded = True
            return {"code": 0}

    client = FakeIma()
    monkeypatch.setattr(extract, "_get_ima_client", lambda: client)
    data = {
        "source": "github",
        "full_name": "example/research-guide",
        "title": "科研研究指南",
        "url": "https://github.com/example/research-guide",
        "description": "研究方法与实验数据分析，论文研究指南。",
        "content_markdown": "研究方法与数据分析的说明。",
        "version": "2.10.0",
        "refined": True,
    }

    assert not extract._upload_to_ima_raw(data, data["url"])
    assert not client.uploaded


def test_local_sink_concise_suffix_unchanged(tmp_path):
    d = _data()
    d["concise"] = True
    sink = extract.LocalMarkdownSink(str(tmp_path))
    assert sink.upload(d, "https://example.com")
    files = list(tmp_path.glob("*.md"))
    assert files[0].name.endswith("_精简.md")
