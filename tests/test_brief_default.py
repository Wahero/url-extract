"""题材判定修复 + 精简版默认交付（v2.13.0）单元测试。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import extract  # noqa: E402
from url_extract import structured as st  # noqa: E402

CONTENT_CREATION_TEXT = (
    "我一天可以发一百条短视频，而且数据特别好。总有人问我天天日更哪来那么多素材。"
    "其实素材不是凭空想出来的，是刷手机刷出来的。你会因为什么内容而停下来，"
    "观众就会为什么内容而停下来。我有四个方向：第一步刷到戳我的内容，"
    "第二步把内容给 AI 提取逐字稿，第三步让 AI 帮我猜透为什么能爆。"
    "这样你就有永远发不完的内容，评论区继续问。"
)

SPORTS_TEXT = (
    "宽距靠墙静蹲训练：背贴墙，双脚分开大于肩宽，脚尖外展，屈膝蹲成静蹲。"
    "呼气双手朝左脚尖方向下压，上身从髋部向前折，停半秒缓慢还原。"
    "股四头肌和臀部持续发力，腹直肌全程收紧。每周练 2-3 次，练 2-4 轮。"
)


def test_content_creation_not_misjudged_as_sports():
    p = st.detect_profile(CONTENT_CREATION_TEXT)
    assert p["domain"] == "tutorial", f"内容运营类应判为教学，实得 {p['domain']}"


def test_sports_still_detected():
    p = st.detect_profile(SPORTS_TEXT)
    assert p["domain"] == "sports"
    assert p["confidence"] >= 0.45


def test_brief_skeleton_is_short():
    data = {"source": "bilibili", "subtitle": {"available": True, "full_text": SPORTS_TEXT}}
    sk = st.build_skeleton(data, brief=True)
    assert len(sk["sections"]) <= 6
    assert sk["brief"] is True
    titles = [s["title"] for s in sk["sections"]]
    assert "一句话结论" in titles and "关键动作与剂量" in titles


def test_full_skeleton_keeps_twelve_sections():
    data = {"source": "bilibili", "subtitle": {"available": True, "full_text": SPORTS_TEXT}}
    sk = st.build_skeleton(data, brief=False)
    assert len(sk["sections"]) >= 10
    assert sk["brief"] is False


def test_markdown_brief_is_shorter_than_full():
    data = {
        "source": "bilibili",
        "url": "https://www.bilibili.com/video/BV1TEST/",
        "title": "测试",
        "refined": True,
        "subtitle": {"available": True, "full_text": SPORTS_TEXT},
    }
    brief = dict(data, sections_mode="brief")
    full = dict(data, sections_mode="full")
    md_brief = extract._build_markdown_content(brief)
    md_full = extract._build_markdown_content(full)
    assert md_brief.count("\n## ") < md_full.count("\n## ")


def test_cli_exposes_sections_flag():
    import subprocess
    out = subprocess.run([sys.executable, "extract.py", "--help"], capture_output=True, text=True, cwd=str(ROOT))
    assert "--sections" in out.stdout