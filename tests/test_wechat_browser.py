"""微信公众号文章浏览器渲染路径（wechat）单元测试——不联网。"""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract import extract  # noqa: E402
from url_extract import wechat  # noqa: E402

HTML = """
<html><head><title>环境异常</title></head><body>
<h1 class="rich_media_title" id="activity-name">  膝盖变好的6大功臣（抗阻版）  </h1>
<div class="rich_media_meta_list"><span class="rich_media_meta rich_media_meta_text" id="js_name">小宇健身笔记</span>
<span id="publish_time">2026年12月5日 23:11</span></div>
<div id="js_content" class="rich_media_content">
<p>有朋友来反馈：坐了一天，感觉腰背发紧。</p>
<p>动作一 抗阻髋外展</p>
<p>坐姿腰背挺直，弹力带套在两膝上方，做10到15次，做3组。</p>
<img data-src="https://mmbiz.qpic.cn/mmbiz_gif/abc123" />
</div></body></html>
"""


def test_is_wechat_url():
    assert wechat.is_wechat_url("https://mp.weixin.qq.com/s/abc")
    assert not wechat.is_wechat_url("https://example.com/a")
    assert not wechat.is_wechat_url("")


def test_parse_wechat_html_extracts_fields():
    d = wechat.parse_wechat_html(HTML)
    assert "膝盖变好的6大功臣" in d["title"]
    assert d["author"] == "小宇健身笔记"
    assert "2026年12月5日" in d["publish_time"]
    assert "弹力带" in d["content_markdown"]
    assert d["images"] and d["images"][0]["src"].startswith("https://mmbiz.qpic.cn/")


def test_strip_html_removes_scripts():
    out = wechat._strip_html("<script>var x=1;</script><p>你好</p>")
    assert "var x" not in out and "你好" in out


def test_webpage_extractor_prefers_browser_path(monkeypatch):
    fake = {
        "title": "标题",
        "author": "作者",
        "publish_time": "2026-12-05",
        "account": "作者",
        "content_markdown": "正文内容足够长，用于验证抽取路径是否走了浏览器渲染。",
        "images": [{"src": "https://img/1.jpg", "width": 0, "height": 0}],
    }
    monkeypatch.setattr(wechat, "render_wechat", lambda url, **kw: fake)
    data = extract.extract_webpage("https://mp.weixin.qq.com/s/abc")
    assert data["rendered"] is True
    assert data["title"] == "标题"
    assert data["author"] == "作者"
    assert data["image_list"][0]["src"] == "https://img/1.jpg"
    assert "浏览器渲染" in data["note"]


def test_webpage_extractor_falls_back_when_render_fails(monkeypatch):
    monkeypatch.setattr(wechat, "render_wechat", lambda url, **kw: None)
    monkeypatch.setattr(extract, "run_defuddle", lambda link, fmt="": {})
    data = extract.extract_webpage("https://mp.weixin.qq.com/s/abc")
    assert data.get("source") == "webpage"
    assert not data.get("rendered")


def test_rendered_disclaimer_wording():
    d = {"source": "webpage", "rendered": True}
    text = extract._build_source_disclaimer(d, "zh")
    assert "浏览器渲染" in text