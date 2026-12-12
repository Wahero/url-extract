"""card_builder v1.1.0 单元测试（训练卡功能）"""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from url_extract import card_builder as cb  # noqa: E402

try:
    import cv2  # noqa
    HAS_CV2 = True
except ImportError:
    HAS_CV2 = False

try:
    from PIL import Image
    HAS_PIL = True
except ImportError:
    HAS_PIL = False


# ---------------------------------------------------------------- 题材检测
TEACHING_TEXT = (
    '我们做四个动作。第一个单杠悬垂 20-40 秒，做 2 组，休息 1 分钟。'
    '靠墙静蹲 40-60 秒乘3组，每组换深度。脚跟下放 每条腿3组x8-12次，每周2-3次。'
    '等长俯卧撑 15-30 秒，做三组，组间休息约45秒。臀桥 30-60 秒三组。'
    '保持姿势，慢慢下放，教练示范要点，注意呼吸。'
)


def test_detect_eligible_teaching_with_dose():
    r = cb.detect_card_candidate(TEACHING_TEXT)
    assert r['eligible'] is True
    assert r['dose_hits'] >= 3
    assert r['marker_hits'] >= 3
    assert r['evidence']


def test_detect_not_eligible_plain_text():
    r = cb.detect_card_candidate('今天我们聊聊最近发生的一些事情，欢迎大家留言讨论。')
    assert r['eligible'] is False
    assert r['dose_hits'] == 0


def test_detect_not_eligible_without_teaching_markers():
    text = '他走了 10 公里，花了 2 小时，中途休息 3 次，最后 5 公里加速。'
    r = cb.detect_card_candidate(text)
    assert r['eligible'] is False


def test_detect_negative_marker_blocks():
    text = TEACHING_TEXT + ' 本期为新品发布会，限时优惠折扣，直播间见。'
    r = cb.detect_card_candidate(text)
    assert r['eligible'] is False
    assert r['negative_hits']


def test_detect_empty_text():
    r = cb.detect_card_candidate('')
    assert r['eligible'] is False


def test_extract_dose_mentions():
    doses = cb.extract_dose_mentions(TEACHING_TEXT)
    vals = {d['dose'] for d in doses}
    assert any('秒' in v for v in vals)
    assert any('组' in v for v in vals)
    assert all('context' in d and 'kind' in d for d in doses)


def test_extract_dose_mentions_empty():
    assert cb.extract_dose_mentions('') == []


def test_detect_chinese_numeric_doses():
    text = (
        '这个动作叫做髋部重置。先激活核心，保持五秒，然后放松。'
        '接下来做髋屈曲，做整整一分钟。旋转每边三十秒，保持呼吸。'
        '每天重复，坚持大约六周。'
    )
    r = cb.detect_card_candidate(text)
    assert r['eligible'] is True
    assert r['dose_hits'] >= 3


# ---------------------------------------------------------------- 水印
def test_match_keyword_exact_and_fuzzy():
    assert cb._match_keyword('GYMZONE', ['GYMZONE']) is True
    assert cb._match_keyword('GYMLONE.', ['GYMZONE']) is True   # OCR 误读容错
    assert cb._match_keyword('WALL SIT', ['GYMZONE']) is False


def test_match_keyword_empty_keywords():
    assert cb._match_keyword('anything', []) is False


def np_random_frame(seed=0):
    import numpy as np
    rng = np.random.RandomState(seed)
    return rng.randint(0, 255, (402, 852, 3), dtype='uint8')


def test_corner_logo_consistency_detected():
    """同一角落固定叠加 → 应判为角标 logo；随机场景 → 不应判。"""
    if not HAS_CV2:
        pytest.skip('cv2 not installed')
    frames = []
    for i in range(4):
        img = np_random_frame(seed=i)
        cv2.rectangle(img, (700, 10), (840, 45), (255, 255, 255), -1)
        cv2.putText(img, 'LOGO', (705, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        frames.append(img)
    found = cb.detect_static_corner_logos(frames)
    labels = [f[0] for f in found]
    assert 'TR' in labels


def test_corner_logo_not_detected_on_random():
    if not HAS_CV2:
        pytest.skip('cv2 not installed')
    frames = [np_random_frame(seed=i) for i in range(4)]
    found = cb.detect_static_corner_logos(frames)
    assert found == []


def test_remove_watermarks_batch_removes_corner():
    if not HAS_CV2:
        pytest.skip('cv2 not installed')
    frames = []
    for i in range(3):
        img = np_random_frame(seed=i + 10)
        cv2.rectangle(img, (700, 10), (840, 45), (255, 255, 255), -1)
        cv2.putText(img, 'LOGO', (705, 38), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 0, 0), 2)
        frames.append(img)
    clean, report = cb.remove_watermarks_batch(frames, keywords=[], sweep=False)
    assert len(clean) == 3
    assert report['corner_logos']
    # 角标区域应被改动
    before = frames[0][10:45, 700:840]
    after = clean[0][10:45, 700:840]
    assert not (before == after).all()


def test_remove_watermarks_batch_manual_rect():
    if not HAS_CV2:
        pytest.skip('cv2 not installed')
    frames = [np_random_frame(seed=30)]
    clean, report = cb.remove_watermarks_batch(frames, keywords=[], sweep=False,
                                               rects=[(100, 100, 200, 180)], static_corner=False)
    assert report['per_frame'][0]['removed'] >= 1
    assert clean[0][100:180, 100:200].shape == frames[0][100:180, 100:200].shape


def test_crop_subtitle_band():
    if not HAS_CV2:
        pytest.skip('cv2 not installed')
    import numpy as np
    img = np.zeros((402, 852, 3), dtype='uint8')
    out, h = cb.crop_subtitle_band(img, 0.84)
    assert h == int(402 * 0.84)
    assert out.shape[0] == h
    assert out.shape[1] == 852


# ---------------------------------------------------------------- 模板 / 声明
def test_template_contains_personal_use_notice():
    ctx = {
        'title': '测试卡', 'title_accent': '卡', 'subtitle': 's',
        'badges': [{'text': 'b'}], 'exercises': [], 'tips': ['t'],
        'tips_title': '执行要点', 'warn': 'w', 'source_lines': ['src'],
        'hero_image': '', 'hero_quote': '', 'hero_note': '',
    }
    html = cb.render_card_html(ctx)
    assert '不可商用' in html
    assert '使用声明' in html
    assert cb.PERSONAL_USE_NOTICE in html
    assert cb.COPYRIGHT_NOTICE in html


def test_notice_mentions_personal_use_and_non_commercial():
    assert '个人' in cb.PERSONAL_USE_NOTICE
    assert '商用' in cb.PERSONAL_USE_NOTICE
    assert '版权' in cb.COPYRIGHT_NOTICE


def test_render_html_escapes_missing_keys():
    html = cb.render_card_html({'title': 'T'})
    assert '不可商用' in html


def test_card_style_normalization():
    assert cb.normalize_card_style('A') == 'editorial'
    assert cb.normalize_card_style('b') == 'coach'
    assert cb.normalize_card_style('C') == 'notebook'
    assert cb.normalize_card_style('swiss') == 'swiss'
    assert cb.normalize_card_style('') == 'coach'
    assert cb.normalize_card_style('unknown') == 'coach'


def test_card_style_cli_flags():
    src = Path(cb.__file__).read_text(encoding='utf-8')
    assert "'--card-style'" in src
    assert "choices=['A', 'B', 'C', 'D']" in src
    assert "default=CARD_STYLE_DEFAULT" in src


def test_extract_records_card_style():
    import extract
    src = Path(extract.__file__).read_text(encoding='utf-8')
    assert "'style': args.card_style.lower()" in src
    assert "'--card-style'" in src


def test_default_card_style_is_coach():
    html = cb.render_card_html({'title': 'T'})
    assert 'class="theme-coach"' in html
    assert 'card_theme_coach.css' not in html  # CSS is inlined
    assert '--accent: #1b5c45' in html


def test_all_card_styles_render_full_content():
    ctx = {
        'title': '测试卡',
        'title_accent': '卡',
        'subtitle': '6 个动作 · 零器械',
        'eyebrow': 'TRAINING CARD / TEST',
        'badges': [{'text': '每周 3 次'}, {'text': '12 周', 'ghost': True}],
        'hero_image': '',
        'hero_quote': '“一句话结论。”',
        'hero_note': '说明文字。',
        'hero_stat': '7/10',
        'hero_stat_label': '强度',
        'hero_mark': 'ISO',
        'exercises': [{
            'name': '俯卧撑', 'en': 'PUSH-UP', 'goal': '推力',
            'dose': '4 组 × 20–30 秒', 'dose_note': '组间 1 分钟',
            'points': ['要点一', '要点二'], 'advance': '进阶说明', 'image': '',
        }],
        'tips': ['要点'], 'tips_title': '执行要点', 'warn': '注意',
        'plan': [{'day': '周一', 'text': '俯卧撑'}],
        'levels': [{'range': '< 15 秒', 'text': '跪姿开始'}],
        'source_lines': ['<b>来源</b>：测试'],
    }
    for style, theme in [('A', 'editorial'), ('B', 'coach'), ('C', 'notebook'), ('D', 'swiss')]:
        html = cb.render_card_html(ctx, style=style)
        assert f'class="theme-{theme}"' in html
        assert '俯卧撑' in html
        assert '本周安排' in html
        assert '自测等级' in html
        assert '使用声明' in html
        assert '--accent:' in html
        assert 'TRAINING CARD / TEST' in html
        assert '剂量与研究数字均为视频转述' in html


def test_extract_card_auto_uses_structured_content():
    import extract
    src = Path(extract.__file__).read_text(encoding='utf-8')
    assert 'from .card_content import build_card_content' in src
    assert 'build_card_content(data)' in src


def test_english_card_labels():
    ctx = {
        'title': 'Bone Training',
        'title_accent': 'Stronger Bones',
        'subtitle': '5 methods',
        'lang': 'en',
        'badges': [{'text': '3 days/week'}],
        'exercises': [{
            'name': 'Step-Off Jump', 'en': 'STEP-OFF', 'goal': 'Impact',
            'dose': '3 × 10', 'dose_note': 'rest 1 min',
            'points': ['Land softly'], 'advance': 'Build to 50/day', 'image': '',
            'crop': [0.0, 0.0, 0.75, 1.0],
        }],
        'tips': ['Keep it quiet'], 'tips_title': 'Key points', 'warn': 'Stop if bone pain',
        'plan': [{'day': 'Day 1', 'text': 'Jumps + split squat'}],
        'levels': [{'range': 'Baseline', 'text': 'Record jump distance'}],
        'source_lines': ['<b>Source</b>: test'],
    }
    html = cb.render_card_html(ctx, style='B')
    assert 'Key points' in html
    assert 'Weekly plan' in html
    assert 'Test &amp; safety' in html or 'Test & safety' in html
    assert 'USAGE' in html
    assert 'Copyright:' in html
    assert 'Disclaimer:' in html
    assert 'Progress:' in html
    assert '进阶：' not in html
    assert '使用声明' not in html


def test_crop_frame_uses_normalized_coordinates():
    class FakeImage:
        shape = (100, 200, 3)

        def __getitem__(self, key):
            ys, xs = key
            return (ys.start, ys.stop, xs.start, xs.stop)

    out = cb.crop_frame(FakeImage(), [0.5, 0.5, 0.5, 0.5])
    assert out == (50, 100, 100, 200)


def test_cropped_thumb_class():
    html = cb.render_card_html({
        'title': 'T',
        'exercises': [{
            'name': 'A', 'en': 'A', 'goal': '', 'dose': '', 'dose_note': '',
            'points': [], 'advance': '', 'image': 'card_img/frame_001_crop.jpg',
            'crop': [0.0, 0.0, 0.75, 1.0],
        }],
    }, style='B')
    assert 'class="thumb cropped"' in html
