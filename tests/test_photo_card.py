"""照片卡 + 图片内嵌（v2.15.0）单元测试——不联网。"""

import base64
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import card_builder as cb  # noqa: E402

PNG_1x1 = base64.b64decode(
    'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=='
)


def _make_card_dir(tmp_path):
    img_dir = tmp_path / 'card_img'
    img_dir.mkdir(parents=True, exist_ok=True)
    (img_dir / 'p1.png').write_bytes(PNG_1x1)
    (img_dir / 'p2.png').write_bytes(PNG_1x1)
    return img_dir


def test_embed_local_images_keeps_bytes_and_quote(tmp_path):
    _make_card_dir(tmp_path)
    html = tmp_path / 'card.html'
    html.write_text('<img src="card_img/p1.png" alt="x"><img src="card_img/p2.png" alt="y">', encoding='utf-8')
    out = cb.embed_local_images(str(html), str(tmp_path / 'card_embedded.html'))
    text = open(out, encoding='utf-8').read()
    assert text.count('src="data:image/png;base64,') == 2
    assert 'alt="x"' in text and 'alt="y"' in text
    b64 = text.split('base64,')[1].split('"')[0]
    assert base64.b64decode(b64) == PNG_1x1


def test_embed_local_images_leaves_missing_files(tmp_path):
    html = tmp_path / 'card.html'
    html.write_text('<img src="card_img/nope.png" alt="x">', encoding='utf-8')
    out = cb.embed_local_images(str(html), str(tmp_path / 'o.html'))
    assert 'card_img/nope.png' in open(out, encoding='utf-8').read()


def test_photo_card_renders_html_and_pdf(tmp_path):
    img_dir = _make_card_dir(tmp_path)
    content = {
        'title': '测试标题',
        'subtitle': '副标题',
        'photos': [
            {'src': str(img_dir / 'p1.png'), 'caption': '<b>图一</b> 说明'},
            {'src': str(img_dir / 'p2.png'), 'caption': '图二'},
        ],
        'photos_per_row': 2,
        'pdf_name': 'test_photo_card.pdf',
    }
    res = cb.build_card('', content, str(tmp_path / 'out'), card_style='B', embed_images=True)
    assert res['photos'] == 2
    assert res['embedded'] is True
    assert os.path.exists(res['pdf'])
    html = open(res['html'], encoding='utf-8').read()
    assert html.count('data:image/png;base64,') == 2
    assert 'alt="图一 说明"' in html