"""提示詞文件 v2.16.1：Markdown 引用块 + 標題提取 + 去重優先級。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import promptdoc as pd  # noqa: E402

MD = """# 标题

1. **P01 · 粗建模**
   > 参考设定图，用 Three.js 搭建微缩场景粗模：在 config.js 里定义全局尺寸常量。
2. **P02 · 单品管理台**
   > 建立 /admin/ 本地单品工作台，统一注册进 registry.js。
"""


def test_blockquote_prompts_detected():
    cands = pd.detect_prompt_candidates(MD)
    # 两条引用块各自成为候选；带冒号/祈使词的判为 quoted_instruction，其余降为 weak_mention
    assert len(cands) == 2, '两条引用块应各自成为候选'
    assert {c['kind'] for c in cands} == {'quoted_instruction', 'weak_mention'}


def test_blockquote_keeps_stage_title():
    cands = pd.detect_prompt_candidates(MD)
    titles = [c.get('title', '') for c in cands]
    assert any(t.startswith('P01') for t in titles)
    assert any(t.startswith('P02') for t in titles)


def test_consecutive_quotes_not_merged():
    cands = pd.detect_prompt_candidates(MD)
    joined = [c for c in cands if 'config.js' in c['text'] and 'registry.js' in c['text']]
    assert not joined, '相邻引用块不应被并成一条'


def test_dedupe_prefers_higher_confidence():
    txt = "提示词：帮我写一段口播脚本，主题是 {产品}，开头要有冲突。\n"
    cands = pd.detect_prompt_candidates(txt)
    conf, _pend = pd.split_by_confidence(cands, 0.70)
    assert conf and conf[0]['kind'] == 'explicit_quote'


def test_ui_phrase_not_prompt():
    txt = "请在此处购买更多资源，输出将保存在您的账号里。\n"
    cands = pd.detect_prompt_candidates(txt)
    assert not [c for c in cands if c['kind'] == 'imperative_line']