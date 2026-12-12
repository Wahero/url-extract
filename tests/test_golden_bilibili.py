"""Golden tests for the two real Bilibili samples used during development.

These fixtures are trimmed real outputs (metadata + OpenCLI subtitle text).
They lock in the behavior that matters most: topic choice, action doses,
weekly plan, FAQ cap, safety grouping, references, and output modes.
"""
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402
from url_extract import structured as st  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


# ============================================================
# 運動：BV14jxt6xEPE
# ============================================================

def test_sports_golden_fields():
    data = _load("bilibili_sports_isometrics.json")
    sk = st.build_skeleton(data)
    fields = sk["fields"]

    assert sk["domain"] == "sports"
    assert [a["name"] for a in fields["actions"]] == [
        "俯卧撑最低点",
        "深度分腿蹲",
        "克服式等长训练",
        "空心体保持仰卧",
        "靠墙倒立",
        "L字支撑",
    ]
    assert [p["day"] for p in fields["weekly_plan"]] == ["周一", "周二", "周三", "周四", "周五"]
    assert [lv["threshold"] for lv in fields["levels"]] == [
        "不到15秒", "15~30秒", "30~60秒", "超过一分钟",
    ]
    assert 3 <= len(fields["faq"]) <= st.MAX_FAQ
    assert 3 <= len(fields["safety"]) <= 6
    assert any(r["author"] == "Oranchuk" for r in fields["refs"])
    assert any(r["author"] == "Edwards" for r in fields["refs"])


def test_sports_action_table_has_real_doses_without_session_or_single_rep_noise():
    data = _load("bilibili_sports_isometrics.json")
    sk = st.build_skeleton(data)
    table = st._render_actions(sk)
    assert "四组20~30秒" in table
    assert "3~5秒" in table
    assert "五次" in table
    assert "15 分钟" not in table
    assert "| 一次 |" not in table


def test_sports_refined_draft_and_full_concise_modes():
    data = _load("bilibili_sports_isometrics.json")

    refined = dict(data, refined=True)
    draft = extract._build_markdown_content(refined)
    assert "关键动作与剂量" in draft
    assert "字幕来源：B站自动字幕（OpenCLI）" in draft
    assert "TODO(结构化叙述)" in draft

    full = dict(data, refined=False, concise=False)
    full_md = extract._build_markdown_content(full)
    assert "视频概览" in full_md
    assert "视频字幕（完整转录）" in full_md
    assert "TODO(结构化叙述)" not in full_md

    concise = dict(data, refined=False, concise=True)
    concise_md = extract._build_markdown_content(concise)
    assert "视频字幕（完整转录）" in concise_md
    assert "视频概览" not in concise_md
    assert "重要声明" in concise_md


def test_sports_draft_is_rejected_by_final_validator():
    data = _load("bilibili_sports_isometrics.json")
    data["refined"] = True
    draft = extract._build_markdown_content(data)
    with pytest.raises(ValueError, match="unfinished structured draft"):
        extract._validate_final_markdown(draft, data)


# ============================================================
# 教學：BV1ukCvzCErt
# ============================================================

def test_tutorial_golden_fields_and_no_file_counts_as_doses():
    data = _load("bilibili_tutorial_agents.json")
    sk = st.build_skeleton(data)
    assert sk["domain"] == "tutorial"
    assert sk["profile"]["label"] == "教学 / 技能"
    raws = [d["raw"] for d in sk["fields"]["doses"]]
    assert "309个" not in raws
    assert "398个" not in raws
    assert len(sk["fields"]["faq"]) <= st.MAX_FAQ


def test_tutorial_refined_uses_tutorial_sections_not_review_sections():
    data = _load("bilibili_tutorial_agents.json")
    data["refined"] = True
    md = extract._build_markdown_content(data)
    assert "步骤要点" in md or "操作要领与常见错误" in md
    assert "评测对象与测试平台" not in md
    assert "TODO(结构化叙述)" in md


def test_tutorial_collect_text_does_not_mix_description_outline():
    data = _load("bilibili_tutorial_agents.json")
    text = st.collect_text(data)
    assert "核心内容导览" not in text
    assert "最近知名的推特主" in text
