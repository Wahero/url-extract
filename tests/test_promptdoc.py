"""提示詞提取與「提示詞生成提示詞」文档（v2.16.0）单元测试——不联网。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import extract  # noqa: E402
from url_extract import promptdoc as pd  # noqa: E402
from url_extract import structured as st  # noqa: E402

SAMPLE = ("""今天讲三个提示词。

提示词：请你扮演一位资深短视频编导，帮我写一条 60 秒的口播脚本，主题是「{产品}」，
开头三秒制造一个反常识冲突。

「帮我生成一张赛博朋克风格的城市夜景图，霓虹灯，雨天，35mm 胶片质感，竖版 9:16」

所谓镜头语言和画风统一，其实要先定好视觉基准。

You are a senior prompt engineer. Rewrite the draft prompt into Role, Task, Constraints, Output.
""")


def test_detect_explicit_marker():
    cands = pd.detect_prompt_candidates(SAMPLE)
    assert any(c['kind'] == 'explicit_quote' for c in cands)
    assert any('扮演一位资深短视频编导' in c['text'] for c in cands)


def test_detect_quoted_instruction():
    cands = pd.detect_prompt_candidates(SAMPLE)
    hit = [c for c in cands if c['kind'] == 'quoted_instruction']
    assert hit and '赛博朋克' in hit[0]['text']


def test_detect_imperative_line():
    cands = pd.detect_prompt_candidates(SAMPLE)
    assert any(c['kind'] == 'imperative_line' and 'prompt engineer' in c['text'] for c in cands)


def test_weak_candidates_go_to_pending():
    conf, pend = pd.split_by_confidence(pd.detect_prompt_candidates(SAMPLE), 0.70)
    assert len(conf) >= 3
    assert pend, '含关键词但不确定的条目应进待确认'
    assert all(float(c['confidence']) < 0.70 for c in pend)


def test_overlap_dedupe():
    cands = pd.detect_prompt_candidates(SAMPLE)
    keys = [pd._norm(c['text']) for c in cands]
    for i, k in enumerate(keys):
        for j, k2 in enumerate(keys):
            if i != j:
                assert not (k and k2 and k in k2 and k != k2), '互相包含的候选应被去重'


def test_render_doc_declares_itself():
    conf, pend = pd.split_by_confidence(pd.detect_prompt_candidates(SAMPLE), 0.70)
    doc = pd.render_prompt_doc(
        {'title': '测试标题', 'url': 'https://example.com/x', 'source_label': 'B站视频《测试》',
         'extract_method': '文本扫描', 'threshold': 0.70, 'version': '2.16.0'},
        conf, pend)
    assert '提示词生成提示词文档' in doc
    assert '待确认' in doc
    assert '来源与版权' in doc
    assert 'https://example.com/x' in doc


def test_default_prompt_doc_path():
    p = extract._default_prompt_doc_path({'source': 'bilibili', 'title': '测试标题'}, '/tmp/out.json')
    assert p.endswith('B站视频提示词_测试标题.md')
    assert p.startswith('/tmp')


def test_structured_exposes_prompt_field():
    data = {'source': 'bilibili', 'subtitle': {'available': True, 'full_text': SAMPLE}}
    sk = st.build_skeleton(data)
    assert 'prompts' in sk['fields']
    assert len(sk['fields']['prompts']) >= 1


def test_source_label_and_text_helpers():
    data = {'source': 'bilibili', 'title': '某视频', 'subtitle': {'available': True, 'full_text': '提示词：写一段脚本'}}
    assert 'B站视频' in extract._source_label_for(data)
    assert '提示词' in extract._prompt_source_text(data)