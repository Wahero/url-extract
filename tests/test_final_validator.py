"""Final Markdown validator tests (no network)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import extract  # noqa: E402


def _valid_opencli_doc() -> str:
    return """# 标题

> 来源：B站视频 · UP主：测试
> 字幕来源：B站自动字幕（OpenCLI）

## 一句话结论

内容。

## 动作表

| 动作 | 剂量 |
| --- | --- |
| 俯卧撑 | 四组20~30秒 |

## 来源与声明

- 自动字幕，非官方。
"""


def test_valid_markdown_passes():
    data = {
        "source": "bilibili",
        "subtitle": {"available": True, "source": "opencli-auto", "lan": "B站自动字幕（OpenCLI）"},
    }
    extract._validate_final_markdown(_valid_opencli_doc(), data)


def test_table_column_mismatch_is_rejected():
    content = _valid_opencli_doc().replace(
        "| 俯卧撑 | 四组20~30秒 |",
        "| 俯卧撑 | 四组20~30秒 | 多出来一列 |",
    )
    try:
        extract._validate_final_markdown(content)
    except ValueError as exc:
        assert "table row column mismatch" in str(exc)
    else:
        raise AssertionError("column mismatch should be rejected")


def test_escaped_pipe_does_not_break_table():
    content = _valid_opencli_doc().replace(
        "| 俯卧撑 | 四组20~30秒 |",
        r"| 俯卧撑 \| 变式 | 四组20~30秒 |",
    )
    extract._validate_final_markdown(content)


def test_empty_section_is_rejected():
    content = _valid_opencli_doc().replace("## 一句话结论\n\n内容。", "## 一句话结论\n\n## 动作表")
    try:
        extract._validate_final_markdown(content)
    except ValueError as exc:
        assert "empty section" in str(exc)
    else:
        raise AssertionError("empty section should be rejected")


def test_opencli_subtitle_cannot_be_presented_as_official():
    content = _valid_opencli_doc().replace(
        "字幕来源：B站自动字幕（OpenCLI）",
        "字幕来源：官方字幕",
    ).replace("自动字幕，非官方。", "官方字幕。")
    data = {
        "source": "bilibili",
        "subtitle": {"available": True, "source": "opencli-auto", "lan": "B站自动字幕（OpenCLI）"},
    }
    try:
        extract._validate_final_markdown(content, data)
    except ValueError as exc:
        assert "auto-subtitle" in str(exc) or "official subtitle" in str(exc)
    else:
        raise AssertionError("official claim for OpenCLI subtitle should be rejected")


def test_non_video_source_rejects_video_header():
    content = """# 仓库

> 来源：GitHub · 字幕来源：官方字幕

## 概览

内容。

## 来源

- 原始链接
"""
    data = {"source": "github", "subtitle": {"available": False}}
    try:
        extract._validate_final_markdown(content, data)
    except ValueError as exc:
        assert "video-only field" in str(exc)
    else:
        raise AssertionError("non-video header should be rejected")


def test_unfinished_draft_is_still_rejected():
    try:
        extract._validate_final_markdown("# 标题\n\n## 摘要\n\n<!-- TODO(结构化叙述): 补写 -->")
    except ValueError as exc:
        assert "unfinished structured draft" in str(exc)
    else:
        raise AssertionError("draft should be rejected")
