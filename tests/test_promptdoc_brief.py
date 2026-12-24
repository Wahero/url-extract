"""提示词文档人读模式（brief）单元测试。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import promptdoc_brief as pb  # noqa: E402


def test_condense_takes_first_sentence():
    txt = '参考设定图，用 Three.js 搭建微缩场景粗模：定义全局尺寸常量。本步只定体块比例。'
    out = pb.condense_one_line(txt)
    assert out.startswith('参考设定图')
    assert '本步只定体块比例' not in out


def test_condense_truncates_long_text():
    long_txt = '描述' * 300
    out = pb.condense_one_line(long_txt, limit=60)
    assert len(out) <= 61 and out.endswith('…')


def test_condense_keeps_short_line():
    assert pb.condense_one_line('短句。') == '短句。'


def test_brief_doc_has_one_line_per_prompt():
    cands = [
        {'text': '第一步内容很长很长很长很长很长很长很长很长。后面还有第二句。', 'title': 'P01 · 甲',
         'kind': 'explicit_quote', 'confidence': 0.9},
        {'text': '第二步内容。', 'title': 'P02 · 乙', 'kind': 'quoted_instruction',
         'confidence': 0.8},
    ]
    doc = pb.render_prompt_doc_brief({'title': '测试', 'version': '2.17.0'}, cands, [])
    assert '提示词生成提示词文档' in doc
    assert '**01 · P01 · 甲**' in doc and '**02 · P02 · 乙**' in doc
    assert '每条一行，直接复制' in doc
    assert '没有待确认条目' in doc


def test_brief_doc_uses_brief_override():
    cands = [{'text': '原始长文本。', 'title': 'P01', 'brief': '一行版文案。',
               'kind': 'explicit_quote', 'confidence': 0.9}]
    doc = pb.render_prompt_doc_brief({'title': '测试'}, cands, [])
    assert '一行版文案。' in doc
    assert '原始长文本。' not in doc


def test_brief_doc_lists_variants_and_pending():
    cands = [{'text': 'x。', 'title': 'P01', 'kind': 'explicit_quote', 'confidence': 0.9}]
    pend = [{'text': '待定内容', 'kind': 'weak_mention', 'confidence': 0.38}]
    meta = {'title': '测试', 'variants': ['方案甲：玻璃盒小镇', '方案乙：阶梯山城']}
    doc = pb.render_prompt_doc_brief(meta, cands, pend)
    assert '可以替换的视觉方案' in doc and '方案乙：阶梯山城' in doc
    assert '待确认（1 条' in doc