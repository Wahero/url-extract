"""v2.10.0 新增行为测试：默认精炼结构化 / --full 回退完整版 / 评测题材骨架。

覆盖：
1. extract.py CLI 默认 mode = refined（v2.10.0 行为变更）
2. --full 显式回退完整模式
3. --concise 仍走旧纯裁剪
4. 评测/硬件题材判定（显卡类视频不再回退 generic）
5. 评测骨架含「评测对象与测试平台」且能解析视频简介硬件清单
6. 无字幕且非 ASR 时，声明措辞不得声称「ASR 转写」
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402
from url_extract import structured as st  # noqa: E402

REVIEW_TEXT = (
    "这次评测的是蓝戟 Intel Arc A770 16G 显卡，测试维度包括游戏、生产力和 AI 推理。"
    "显卡采用 32 个 Xe 核心，显存 16GB GDDR6，显存带宽 560GB/s。"
    "3DMark Time Spy 跑分约 13000 分，和 4060Ti 几乎贴脸。"
    "3DMark Fire Strike 分数拉胯，打不过不少非公版 3060Ti。"
    "优势是 16GB 大显存和 AV1 硬件编解码，剪辑导出的速度 50 系之前的 N 卡没有一个能打。"
    "短板是驱动拉胯、DX11 帧率拉胯、还吃 CPU。"
    "如果你只玩 DX11 老游戏，这张卡真的不适合你，别硬冲。"
    "注意：二手卡要验金手指和风扇，避坑要点是别买维修卡。"
)


def _review_data(**kw):
    d = {
        "source": "bilibili",
        "title": "16G显存性能堪比5060还在保？只要1200元最具性价比显卡！A770 16G游戏/生产力/AI测试",
        "url": "https://www.bilibili.com/video/BV1TEST/",
        "owner": {"name": "极乐计划"},
        "pubdate": "2026-08-16 17:00:00",
        "duration_sec": 319,
        "desc": "CPU:R5-8400F\n主板:七彩虹B850M ARK\n显卡:蓝戟A770 16G",
        "subtitle": {"available": False, "note": "该视频UP主未上传字幕"},
        "tags": ["显卡", "硬件", "A770", "性价比"],
        "version": "2.10.0",
    }
    d.update(kw)
    return d


# ============================================================
# CLI 默认行为
# ============================================================

def test_cli_registers_full_flag():
    src = Path(extract.__file__).read_text(encoding="utf-8")
    assert "'--full'" in src, "必须注册 --full 选项"
    assert "action='store_true'" in src


def test_default_mode_is_refined():
    """v2.10.0：默认输出改为精炼结构化（不再默认完整版）。"""
    src = Path(extract.__file__).read_text(encoding="utf-8")
    assert "mode = 'refined'" in src
    assert "elif args.full:" in src
    assert "mode = 'concise'" in src


def test_refined_mode_render_has_declaration_no_verbatim():
    d = _review_data(subtitle={"available": False, "note": "该视频UP主未上传字幕"})
    d["refined"] = True
    md = extract._build_markdown_content(d)
    assert "重要声明" in md
    assert "一句话结论" in md
    # 声明不得谎称 ASR 转写
    assert "AI 语音识别（ASR）转写整理" not in md


def test_full_mode_still_has_overview_and_comments():
    d = _review_data()
    md = extract._build_markdown_content(d)
    assert "视频概览" in md
    assert "参考资料" in md


# ============================================================
# 评测题材判定与骨架
# ============================================================

def test_detect_review_domain():
    p = st.detect_profile(REVIEW_TEXT)
    assert p["domain"] == "review", f"应判为评测题材，实得 {p['domain']}"
    assert p["label"] == "评测 / 硬件"


def test_review_skeleton_sections():
    sk = st.build_skeleton(_review_data())
    titles = [s["title"] for s in sk["sections"]]
    assert "评测对象与测试平台" in titles
    assert "关键性能数据" in titles
    assert "优势与亮点" in titles
    assert "短板与局限" in titles
    assert "注意事项与避坑" in titles


def test_review_platform_table_parses_desc():
    sk = st.build_skeleton(_review_data())
    body = st._render_platform(sk)
    assert "| CPU | R5-8400F |" in body
    assert "| 显卡 | 蓝戟A770 16G |" in body


def test_review_no_desc_yields_empty_platform():
    sk = st.build_skeleton(_review_data(desc=""))
    assert st._render_platform(sk) == ""


def test_review_not_confused_by_generic_words():
    """「游戏 / 数据」这类泛词不应把非评测题材判成评测。"""
    assert st.detect_profile("这项研究综述了运动干预对血压的影响，样本量为 270 项试验。")["domain"] == "research"
    assert st.detect_profile("这份教程教你如何配置开发环境。第一步，安装依赖；第二步，修改配置文件。")["domain"] == "tutorial"


def test_review_render_has_no_full_transcript():
    d = _review_data(subtitle={"available": True, "lan": "中文（官方字幕）", "full_text": REVIEW_TEXT})
    md = st.render_structured_markdown(d)
    assert "重要声明" in md
    # 不得整块搬运转写
    for i in range(0, max(1, len(REVIEW_TEXT) - 150)):
        assert REVIEW_TEXT[i:i + 150] not in md
