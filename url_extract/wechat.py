"""微信公众号文章抽取（浏览器渲染路径）。

mp.weixin.qq.com 对普通 requests / defuddle 一律返回「环境异常，完成验证后即可继续访问」
的验证页，正文拿不到；必须用真实浏览器渲染才能读到 #js_content。

本模块提供：
  - is_wechat_url(url)      判断是不是公众号文章
  - parse_wechat_html(html)  从渲染后的 HTML 解析（纯函数，可离线单测）
  - render_wechat(url)       真正开浏览器渲染，返回结构化字段

依赖 playwright + chromium；缺失或渲染失败时返回 None，由调用方回退 defuddle。
"""

import glob
import os
import re

WECHAT_HOSTS = ("mp.weixin.qq.com",)

WECHAT_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15 "
    "(KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1 "
    "MicroMessenger/8.0.42(0x18002a2f) NetType/WIFI Language/zh_CN"
)

# 在页面上下文里取结构化字段（比正则稳）
EXTRACT_JS = """() => {
  const t = (sel) => { const el = document.querySelector(sel); return el ? (el.textContent || '').trim() : ''; };
  const body = document.querySelector('#js_content');
  return {
    title: t('#activity-name') || (document.querySelector('meta[property="og:title"]') || {}).content || document.title,
    author: t('#js_name') || t('#js_author_name') || (document.querySelector('meta[name="author"]') || {}).content || '',
    publish_time: t('#publish_time') || '',
    account: t('#js_profile_qrcode_profile_nickname') || '',
    body: body ? body.innerText : '',
    images: body ? Array.from(body.querySelectorAll('img')).map(i => ({
      src: i.getAttribute('data-src') || i.src || '',
      width: i.naturalWidth || 0, height: i.naturalHeight || 0
    })).filter(x => x.src) : []
  };
}"""


def is_wechat_url(url: str) -> bool:
    """判断 URL 是否是微信公众号文章。"""
    if not url:
        return False
    low = str(url).lower()
    return any(host in low for host in WECHAT_HOSTS)


def _strip_html(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html or "", flags=re.IGNORECASE)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.IGNORECASE)
    text = re.sub(r"<br\s*/?>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"</p>|</div>|</section>|</h[1-6]>", "\n", text, flags=re.IGNORECASE)
    text = re.sub(r"<[^>]+>", "", text)
    text = (text.replace("&nbsp;", " ").replace("&amp;", "&")
            .replace("&lt;", "<").replace("&gt;", ">").replace("&quot;", '"'))
    lines = [ln.strip() for ln in text.splitlines()]
    out, blank = [], 0
    for ln in lines:
        if not ln:
            blank += 1
            if blank <= 1:
                out.append("")
            continue
        blank = 0
        out.append(ln)
    return "\n".join(out).strip()


def parse_wechat_html(html: str) -> dict:
    """从渲染后的 HTML 解析公众号文章（纯函数，无网络）。

    优先按 #js_content 容器取正文；取不到就退回整页去标签。
    """
    html = html or ""
    title = ""
    m = re.search(r"id=\"activity-name\"[^>]*>([\s\S]{0,300}?)</", html)
    if m:
        title = _strip_html(m.group(1))
    if not title:
        m = re.search(r"<meta\s+property=\"og:title\"\s+content=\"([^\"]+)\"", html)
        title = (m.group(1) if m else "").strip()
    if not title:
        m = re.search(r"<title>([\s\S]{0,200}?)</title>", html)
        title = _strip_html(m.group(1)) if m else ""

    author = ""
    m = re.search(r"id=\"js_name\"[^>]*>([\s\S]{0,200}?)</", html)
    if m:
        author = _strip_html(m.group(1))
    if not author:
        m = re.search(r"<meta\s+name=\"author\"\s+content=\"([^\"]+)\"", html)
        author = (m.group(1) if m else "").strip()

    published = ""
    m = re.search(r"id=\"publish_time\"[^>]*>([\s\S]{0,120}?)</", html)
    if m:
        published = _strip_html(m.group(1))

    body = ""
    m = re.search(r"id=\"js_content\"[\s\S]*?</div>\s*</div>", html)
    if m:
        body = _strip_html(m.group(0))
    if not body or len(body) < 80:
        body = _strip_html(html)

    images = []
    for mm in re.finditer(r"<img[^>]*data-src=\"([^\"]+)\"[^>]*>", html):
        images.append({"src": mm.group(1), "width": 0, "height": 0})

    return {
        "title": title.strip(),
        "author": author.strip(),
        "publish_time": published.strip(),
        "content_markdown": body.strip(),
        "images": images,
    }


def _chromium_executable():
    """在 Playwright 默认路径失效时，从缓存目录里找 chromium。"""
    patterns = [
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux/chrome"),
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux64/chrome"),
        "/root/.cache/ms-playwright/chromium-*/chrome-linux/chrome",
    ]
    for pat in patterns:
        hits = sorted(glob.glob(pat))
        if hits:
            return hits[-1]
    return ""


def browser_available() -> bool:
    """playwright 是否可用。"""
    try:
        import playwright  # noqa: F401
    except Exception:
        return False
    return True


def render_wechat(url: str, timeout: int = 60, wait_ms: int = 4000) -> dict:
    """用浏览器渲染公众号文章，返回结构化字段；失败返回 None。

    返回 dict：title / author / publish_time / content_markdown / images
    """
    if not browser_available():
        return None
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        return None

    data = None
    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch(
                    headless=True,
                    args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
                )
            except Exception:
                exe = _chromium_executable()
                if not exe:
                    return None
                browser = p.chromium.launch(
                    headless=True, executable_path=exe,
                    args=["--no-sandbox", "--disable-blink-features=AutomationControlled"],
                )
            ctx = browser.new_context(
                user_agent=WECHAT_UA, locale="zh-CN",
                viewport={"width": 414, "height": 896},
            )
            page = ctx.new_page()
            page.goto(url, wait_until="domcontentloaded", timeout=timeout * 1000)
            page.wait_for_timeout(wait_ms)
            data = page.evaluate(EXTRACT_JS)
            html = page.content()
            browser.close()
    except Exception as e:
        print("[WECHAT] 浏览器渲染失败：%s" % e, file=__import__("sys").stderr)
        return None

    if not data:
        return None
    body = (data.get("body") or "").strip()
    title = (data.get("title") or "").strip()
    # 命中「环境异常」验证页 → 视为失败，交由调用方回退
    if "环境异常" in body[:200] or "完成验证后即可继续访问" in body[:200]:
        return None
    if not body and not title:
        return None
    parsed = {
        "title": title,
        "author": (data.get("author") or "").strip(),
        "publish_time": (data.get("publish_time") or "").strip(),
        "account": (data.get("account") or "").strip(),
        "content_markdown": body,
        "images": data.get("images") or [],
    }
    if not parsed["content_markdown"]:
        fallback = parse_wechat_html(html)
        parsed["content_markdown"] = fallback["content_markdown"]
        if not parsed["title"]:
            parsed["title"] = fallback["title"]
    return parsed