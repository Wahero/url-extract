#!/usr/bin/env python3
"""
通用内容抽取脚本 v2.6.1
支持来源：B站视频、GitHub仓库、一般网页URL、腾讯微视视频（降级方案）
v2.6.1 新增：跨平台 ASR backend 抽象（apple-speech → whisper → google-cloud）
v2.6 新增：小红书视频笔记自动走 CDN→ASR 抽取完整转写（无需登录）
增强：抽取后自动导入 IMA 知识库，支持上传 Markdown 精华文档到「RAW」个人知识库

v2.5.1 变更：修复 --ima-raw 在 B站无字幕时仍上传空壳 Markdown 的 bug，增加安全守卫：无字幕且无 --ima-raw-md 时阻止上传并提示正确流程。
v2.5 变更：修复 --ima-raw 上传 Markdown 不完整 bug（B站无字幕时 _build_markdown_content() 只输出标题+空壳+评论）；
         重写 _build_markdown_content() 为来源感知的完整结构化输出（视频概览表格/字幕全文/标签/评论精选/仓库概览等）；
         新增 --ima-raw-md 参数，支持指定外部 Markdown 文件优先上传 agent 生成的高质量精华文档。
v2.4 变更：IMA 凭证改为仅从环境变量读取，不持久化存储；--ima-raw 上传完整 Markdown 文档而非 URL。
v2.3 变更：新增 --ima-raw 自动导入 IMA「RAW」个人知识库，导入前去重检查。
v2.2 变更：集成 IMA OpenAPI，支持抽取结果一键导入知识库（--upload-ima）。
v2.1 变更：集成 defuddle CLI 替代 WebFetch，实现本地化网页内容提取，
输出更干净、更省 token 的 Markdown/JSON 内容。

用法：
    python3 extract.py "<链接>" --output <json路径>
    python3 extract.py "https://b23.tv/xxx" --output result.json
    python3 extract.py "https://example.com/article" --output result.json --upload-ima --ima-kb "我的知识库"
    python3 extract.py "https://example.com/article" --output result.json --ima-raw

    IMA 凭证通过环境变量提供（不持久化）：
    export IMA_OPENAPI_CLIENTID="你的ClientID"
    export IMA_OPENAPI_APIKEY="你的APIKey"

依赖：requests, beautifulsoup4, defuddle (npm CLI)
"""
import sys
import os
import re
import json
import subprocess
import argparse
import logging
import time
import hashlib
import urllib.parse
import ipaddress
import socket
from datetime import datetime, timezone, timedelta
from urllib.parse import urlparse
from typing import Protocol

try:
    from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type
    _HAS_TENACITY = True
except ImportError:
    _HAS_TENACITY = False
    # 提供 no-op 占位，让无 tenacity 环境下代码仍可 import（仅失去重试能力）
    def retry(*dargs, **dkwargs):
        if len(dargs) == 1 and callable(dargs[0]) and not dkwargs:
            return dargs[0]
        def decorator(fn):
            return fn
        return decorator
    def stop_after_attempt(_): return None
    def wait_exponential(**_): return None
    def retry_if_exception_type(_): return None

# 必要的核心依赖：直接 import 让 ImportError 自然抛出。
# 库使用者可以 try/except ImportError 捕获，应用使用者也会看到清晰的错误。
import requests
import jinja2

CST = timezone(timedelta(hours=8))

# 版本号（单一来源，与 pyproject.toml 保持同步）
__version__ = '2.17.1'


def _configure_stdio_utf8() -> None:
    """Make CLI logs readable on Windows (cp936) without affecting library use."""
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if not reconfigure:
            continue
        try:
            reconfigure(encoding='utf-8', errors='replace')
        except (AttributeError, ValueError):
            pass

# 通用 UA（所有请求都用）
_UA = 'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36'

# 通用 headers（不含 Referer，给非 B站请求用，避免被跨源拒）
BASE_HEADERS = {'User-Agent': _UA}

# B站专用 headers（含 Referer，给 B站 API 用）
HEADERS = {**BASE_HEADERS, 'Referer': 'https://www.bilibili.com/'}
BILI_HEADERS = HEADERS  # 别名，更显式


# 非 B站请求的统一重试包装（URLError/ConnectionError/Timeout 自动重试）
_DEFAULT_RETRY = int(os.environ.get('EXTRACT_HTTP_RETRY', '2'))


def safe_request(method: str, url: str, max_retries: int = _DEFAULT_RETRY,
                 backoff: float = 1.0, timeout: float = 30, **kwargs):
    """带重试的 requests 调用（内置 SSRF 重定向校验）。

    重试策略（``max_retries`` 是「总调用次数」，默认 2 → 最多调用 2 次）：
      - ConnectionError / Timeout      → 重试（瞬时网络问题居多）
      - HTTP 429 / 5xx                 → 重试（尊重 Retry-After，上限 10 秒）
      - 其它 4xx                       → 不重试（业务错误，重试无意义）

    重定向处理：关闭 requests 的自动跳转，改为手动跟随并**逐跳校验**目标主机，
    防止通过 30x 跳转到内网（SSRF）。最多跟随 10 跳。

    ``timeout`` 默认 30 秒；任何情况下都不允许无限等待。
    通过环境变量 EXTRACT_HTTP_RETRY 可调整总调用次数。
    """
    import time as _time
    from urllib.parse import urljoin
    # 关闭自动跳转，由下方手动跟随并逐跳校验（防 SSRF 跳转）
    kwargs['allow_redirects'] = False
    attempts = max(1, max_retries)
    last_exc: Exception | None = None
    current_url = url
    for attempt in range(1, attempts + 1):
        try:
            r = requests.request(method, current_url, timeout=timeout, **kwargs)
            # 手动跟随重定向，逐跳 SSRF 校验
            _hops = 0
            while r.is_redirect and r.status_code in (301, 302, 303, 307, 308):
                loc = r.headers.get('Location')
                if not loc:
                    break
                next_url = urljoin(current_url, loc)
                validate_url(next_url)  # 逐跳校验目标主机
                current_url = next_url
                _hops += 1
                if _hops > 10:
                    raise requests.exceptions.TooManyRedirects("重定向次数过多，已中止")
                r = requests.request(method, current_url, timeout=timeout, **kwargs)
            r.raise_for_status()
            return r
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
            last_exc = e
            if attempt >= attempts:
                print(f"[retry] {method} {url} exhausted {attempts} attempts: {e}", file=sys.stderr)
                raise
            print(f"[retry] {method} {url} attempt {attempt}/{attempts} failed: {e}", file=sys.stderr)
            _time.sleep(backoff * attempt)
        except requests.exceptions.HTTPError as e:
            status = e.response.status_code if e.response is not None else 0
            retryable = status == 429 or 500 <= status < 600
            if not retryable or attempt >= attempts:
                raise
            delay = backoff * attempt
            ra = e.response.headers.get("Retry-After", "") if e.response is not None else ""
            if ra.isdigit():
                delay = min(float(ra), 10.0)
            print(f"[retry] {method} {url} HTTP {status}, retrying in {delay:.0f}s", file=sys.stderr)
            _time.sleep(delay)
    # 不会到这里（最后一次失败 raise），但类型检查要 return
    if last_exc:
        raise last_exc
    return None  # type: ignore


# B站 Cookie 全局状态（可选，由 set_bili_cookies() 注入）
# 用途：未登录 IP 容易被 B 站风控（-352/-412/-799/-101），
#      注入 SESSDATA 后可大幅降低风控触发概率。
_BILI_COOKIES = {
    'SESSDATA': None,
    'bili_jct': None,
    'DedeUserID': None,
    'DedeUserID__ckMd5': None,
}

# B站风控响应码（code 字段非 0 时表示风控或鉴权失败）
# 完整列表参考 https://github.com/SocialSisterYi/bilibili-API-collect/blob/master/docs/misc/errcode.md
_BILI_RISK_CODES = {
    -101: '未登录或登录已过期（Cookie 缺失或失效）',
    -352: '风控等级升级（请稍后重试或注入 SESSDATA）',
    -412: '请求被拦截（IP 触发风控）',
    -799: '请求过于频繁（被限流）',
    -509: '请求频率超限（限流）',
    -1200: 'API 调用被风控（需 SESSDATA）',
}

# 模板与来源前缀
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
TEMPLATES_DIR = os.path.join(_SCRIPT_DIR, 'templates')
_SOURCE_PREFIX = {
    'bilibili': 'B站视频精华_',
    'github': 'GitHub精华_',
    'weishi': '视频精华_',
    'webpage': '网页精华_',
    'youtube': 'YouTube精华_',
    'xiaohongshu': '小红书精华_',
    'douyin': '抖音精华_',
}

def set_bili_cookies(sessdata: str = None, bili_jct: str = None, dedeuserid: str = None, dedeuserid_ckmd5: str = None) -> None:
    """注入 B站 Cookie（用于缓解风控）。任一参数为 None 则不更新该项。

    推荐通过命令行参数 --sessdata / --bili-jct / --dedeuserid 间接调用。
    也可通过环境变量 BILIBILI_SESSDATA / BILIBILI_BILI_JCT / BILIBILI_DEDEUSERID 设置。
    """
    if sessdata is not None:
        _BILI_COOKIES['SESSDATA'] = sessdata
    if bili_jct is not None:
        _BILI_COOKIES['bili_jct'] = bili_jct
    if dedeuserid is not None:
        _BILI_COOKIES['DedeUserID'] = dedeuserid
    if dedeuserid_ckmd5 is not None:
        _BILI_COOKIES['DedeUserID__ckMd5'] = dedeuserid_ckmd5


def _bili_cookie_header() -> str:
    """把 _BILI_COOKIES 序列化成 Cookie 请求头字段（只包含非空项）。"""
    parts = []
    for k, v in _BILI_COOKIES.items():
        if v:
            parts.append(f'{k}={v}')
    return '; '.join(parts)


class BilibiliRiskControlError(Exception):
    """B站风控异常。当接口返回 code ∈ _BILI_RISK_CODES 时抛出。"""
    def __init__(self, code: int, message: str, bvid_or_aid: str = ''):
        self.code = code
        self.message = message
        self.bvid_or_aid = bvid_or_aid
        hint = _BILI_RISK_CODES.get(code, '未知风控码')
        super().__init__(f'B站风控触发 (code={code} {hint}): {message} [bvid/aid={bvid_or_aid}]')


class BilibiliTransientError(Exception):
    """B站暂时性错误（429/5xx），有限重试后仍失败时抛出。"""
    def __init__(self, status: int, message: str = '', bvid_or_aid: str = ''):
        self.status = status
        self.bvid_or_aid = bvid_or_aid
        super().__init__(f'B站暂时性错误 (HTTP {status}): {message} [bvid/aid={bvid_or_aid}]')


def _check_bili_risk(d: dict, bvid_or_aid: str = '') -> None:
    """检查 B站 API 响应是否为风控。是则抛出 BilibiliRiskControlError。"""
    code = d.get('code')
    if code is None or code == 0:
        return
    if code in _BILI_RISK_CODES:
        raise BilibiliRiskControlError(code, d.get('message', ''), bvid_or_aid)
    # 其它非 0 code 仍然静默返回给上层（兼容 tags/replies 等容错场景）


def _bili_retry():
    """tenacity 重试装饰器工厂：3 次，指数退避 1s/2s/4s。

    仅对风控、暂时性错误与网络抖动重试；4xx 业务错误立即失败，避免无界重试。
    """
    if not _HAS_TENACITY:
        # 无 tenacity 时退化为空装饰器（不重试）
        def decorator(fn):
            return fn
        return decorator
    return retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type((
            BilibiliRiskControlError,
            BilibiliTransientError,
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
        )),
        reraise=True,
    )


def _bili_get(url: str, params: dict, bvid_or_aid: str = '', timeout: int = 15):
    """带 Cookie + 风控检测 + 有限重试的 B站 GET 请求。返回 dict。"""
    headers = dict(HEADERS)
    cookie_str = _bili_cookie_header()
    if cookie_str:
        headers['Cookie'] = cookie_str

    # 如果启用 wbi 签名，先签名（注意：签名后 params 不再可变）
    if _WBI_ENABLED:
        params = _wbi_sign(params)

    @_bili_retry()
    def _do_get():
        r = requests.get(url, params=params, headers=headers, timeout=timeout)
        try:
            status = int(getattr(r, 'status_code', 200) or 200)
        except (TypeError, ValueError):
            status = 200
        if status == 412:
            # HTTP 层 412 与 JSON code=-412 是两种不同的风控表现，统一转成可重试异常。
            raise BilibiliRiskControlError(-412, 'HTTP 412 风控拦截', bvid_or_aid)
        if status in (429, 500, 502, 503, 504):
            retry_after = ''
            try:
                retry_after = r.headers.get('Retry-After', '')
            except Exception:
                pass
            detail = f'HTTP {status}' + (f'，Retry-After={retry_after}s' if retry_after else '')
            raise BilibiliTransientError(status, detail, bvid_or_aid)
        r.raise_for_status()
        d = r.json()
        _check_bili_risk(d, bvid_or_aid)
        return d
    return _do_get()



# ============================================================
# B站 wbi 签名（参考 socialsisteryi/bilibili-API-collect）
# ============================================================
#
# 用途：view / player / reply 等接口在某些 IP/UA 组合下会被 B 站拦截，
#      即使无 Cookie，加 wbi 签名也能提高成功率。
# 算法：从 nav 接口拿 wbi_img，提取 key，排序 md5 后取前 32 位作 mixin_key，
#      对请求参数按 key 排序 + 编码 + 加 wts + 计算 w_rid。
#
# 启用方式：--wbi-sign on（默认 off，因为 nav 接口本身有调用成本）
#
# 参考：https://github.com/SocialSisterYi/bilibili-API-collect/blob/master/docs/misc/sign/wbi.md

_WBI_MIXIN_KEY_TABLE = [
    46, 47, 18, 2, 53, 8, 23, 32, 15, 50, 10, 31, 58, 3, 45, 35,
    27, 43, 5, 49, 33, 9, 42, 19, 29, 28, 14, 39, 12, 38, 41, 13,
]

# 模块级缓存：避免每次请求都调 nav 接口
_WBI_MIXIN_KEY_CACHE = {'key': None, 'expires_at': 0}
_WBI_TTL_SEC = 3600  # 1 小时

# 是否启用 wbi 签名的开关（由 --wbi-sign CLI 参数控制）
_WBI_ENABLED = False


def set_wbi_enabled(enabled: bool) -> None:
    """启用/禁用 wbi 签名。"""
    global _WBI_ENABLED
    _WBI_ENABLED = bool(enabled)


def _get_mixin_key() -> str:
    """获取 wbi 签名用的 mixin_key（带 1 小时缓存）。失败时抛 RuntimeError。"""
    now = int(time.time())
    if _WBI_MIXIN_KEY_CACHE['key'] and _WBI_MIXIN_KEY_CACHE['expires_at'] > now:
        return _WBI_MIXIN_KEY_CACHE['key']

    headers = dict(HEADERS)
    cookie_str = _bili_cookie_header()
    if cookie_str:
        headers['Cookie'] = cookie_str
    r = requests.get(
        'https://api.bilibili.com/x/web-interface/nav',
        headers=headers,
        timeout=10,
    )
    r.raise_for_status()
    d = r.json()
    wbi_img = d.get('data', {}).get('wbi_img', {})
    img_url = wbi_img.get('img_url', '')
    sub_url = wbi_img.get('sub_url', '')
    if not img_url or not sub_url:
        raise RuntimeError(f'B站 nav 接口未返回 wbi_img: code={d.get("code")} message={d.get("message")}')

    # 从 URL 末尾提取 32 字符 key（去掉 .png）
    img_key = img_url.rsplit('/', 1)[-1].split('.')[0]
    sub_key = sub_url.rsplit('/', 1)[-1].split('.')[0]
    raw = img_key + sub_key
    mixin = ''.join(raw[i] for i in _WBI_MIXIN_KEY_TABLE)[:32]
    _WBI_MIXIN_KEY_CACHE.update({'key': mixin, 'expires_at': now + _WBI_TTL_SEC})
    return mixin


_SPECIAL_CHARS_RE = re.compile(r"[!'()*]")


def _wbi_sign(params: dict) -> dict:
    """对 params 加 wts + w_rid，返回新 dict（不修改入参）。

    算法：
      1. 加 wts = 当前时间戳
      2. 过滤掉 value 含特殊字符 !'()* 的 key
      3. 按 key 排序
      4. urlencode 后拼接 mixin_key
      5. md5 得到 w_rid
    """
    mixin = _get_mixin_key()
    signed = dict(params)
    signed['wts'] = int(time.time())
    signed = {k: v for k, v in signed.items() if not _SPECIAL_CHARS_RE.search(str(v))}
    signed = dict(sorted(signed.items()))
    query = urllib.parse.urlencode(signed)
    w_rid = hashlib.md5((mixin + query).encode('utf-8')).hexdigest()
    signed['w_rid'] = w_rid
    return signed


# ============================================================
# defuddle CLI 集成（跨平台自动探测）
# ============================================================
#
# 探测顺序：
#   1. 环境变量 DEFUDDLE_BIN（指向 defuddle/npx 可执行文件）
#   2. PATH 中的 defuddle
#   3. PATH 中的 npx / npx.cmd（用 npx defuddle ...）
#   4. 都没找到：不自动安装（安全原则：禁止运行时联网安装依赖，避免触发平台安全扫描）。
#      调用方会降级到 noembed，并在终端给出明确的手动安装指引。
#
# Windows 下 .cmd 文件需 shell=True；通过扩展名自动识别。

import shutil
from pathlib import Path
import tempfile


def _resolve_defuddle() -> tuple[str, bool, str | None]:
    """
    解析 defuddle 入口，返回 (command, needs_shell, workspace_dir)。

    command:
        - 'defuddle ...' 或 'npx defuddle ...' 或绝对路径
    needs_shell:
        - True 表示该命令是 .cmd / .bat（Windows），需要 shell=True
    workspace_dir:
        - 可选的 cwd；找不到时返回 None（让 subprocess.run 用当前目录）
    """
    # 1. 显式覆盖
    override = os.environ.get('DEFUDDLE_BIN')
    if override and os.path.isfile(override):
        return (override, override.lower().endswith(('.cmd', '.bat')), None)

    # 2. PATH 中的 defuddle
    dfd = shutil.which('defuddle')
    if dfd:
        return (dfd, dfd.lower().endswith(('.cmd', '.bat')), None)

    # 3. PATH 中的 npx
    npx = shutil.which('npx') or shutil.which('npx.cmd')
    if npx:
        return (npx, npx.lower().endswith(('.cmd', '.bat')), None)

    # 4. 未找到：不自动安装（安全原则：禁止运行时联网安装依赖，避免触发平台安全扫描）。
    #    调用方会降级到 noembed，并在终端给出明确的手动安装指引。
    print(
        '[defuddle] 未找到 defuddle。网页正文抽取将降级处理。\n'
        '          请手动安装： npm install -g defuddle\n'
        '          或设置环境变量 DEFUDDLE_BIN 指向其可执行文件。',
        file=sys.stderr,
    )
    return ('', False, None)


def _find_local_node_modules() -> str | None:
    """查找本地 node_modules（含 defuddle 的目录）。用于 NODE_PATH 兜底。"""
    candidates = [
        os.environ.get('DEFUDDLE_NODE_PATH'),
        os.path.join(os.getcwd(), 'node_modules'),
        os.path.expanduser('~/.npm-global/lib/node_modules'),
        # 兼容旧版 workbuddy 布局
        os.path.join(
            os.environ.get('USERPROFILE', os.environ.get('HOME', '/tmp')),
            '.workbuddy', 'binaries', 'node', 'workspace', 'node_modules',
        ),
    ]
    for c in candidates:
        if c and os.path.isdir(os.path.join(c, 'defuddle')):
            return c
    return None


# Lazy init：首次调用时再解析（避免 import 触发 npm install / pip install）
_DEFUDDLE_CACHE = {}


def _get_defuddle_cmd():
    """获取 defuddle CLI 路径（首次调用时解析并缓存）。"""
    if 'cmd' not in _DEFUDDLE_CACHE:
        cmd, shell, cwd = _resolve_defuddle()
        _DEFUDDLE_CACHE['cmd'] = cmd
        _DEFUDDLE_CACHE['shell'] = shell
        _DEFUDDLE_CACHE['cwd'] = cwd
    return _DEFUDDLE_CACHE['cmd'], _DEFUDDLE_CACHE['shell'], _DEFUDDLE_CACHE['cwd']

# ============================================================
# yt-dlp CLI 集成（跨平台自动探测，YouTube 视频抽取）
# ============================================================
#
# 探测顺序：
#   1. 环境变量 YTDLP_BIN（指向 yt-dlp 可执行文件）
#   2. PATH 中的 yt-dlp / yt-dlp.exe
#   3. python -m yt_dlp（fallback，需要 yt_dlp Python 包）
#   4. 都没找到：不自动安装（安全原则：禁止运行时联网安装依赖，避免触发平台安全扫描）。
#      调用方会降级到 noembed，并在终端给出明确的手动安装指引。
#   5. 都没有 → 返回空字符串，调用方应走 noembed 降级路径

def _resolve_ytdlp() -> str:
    """解析 yt-dlp 入口，返回命令字符串（含路径）。返回空表示未找到。"""
    # 1. 显式覆盖
    override = os.environ.get('YTDLP_BIN')
    if override and os.path.isfile(override):
        return override

    # 2. PATH 中的 yt-dlp
    ytdlp = shutil.which('yt-dlp') or shutil.which('yt-dlp.exe')
    if ytdlp:
        return ytdlp

    # 3. python -m yt_dlp
    try:
        import yt_dlp
        # python -m yt_dlp 走 -m，需要 sys.executable
        return f'"{sys.executable}" -m yt_dlp'
    except ImportError:
        pass

    # 4. 未找到：不自动安装（安全原则：禁止运行时联网安装依赖，避免触发平台安全扫描）。
    #    调用方会降级到 noembed，并在终端给出明确的手动安装指引。
    print(
        '[yt-dlp] 未找到 yt-dlp。YouTube 元数据/字幕抽取将降级处理。\n'
        '          请手动安装： pip install yt-dlp\n'
        '          或设置环境变量 YTDLP_BIN 指向其可执行文件。',
        file=sys.stderr,
    )
    return ''


# Lazy init：首次调用时再解析
_YTDLP_CACHE = {}


def _get_ytdlp_cmd():
    """获取 yt-dlp CLI 路径（首次调用时解析并缓存）。"""
    if 'cmd' not in _YTDLP_CACHE:
        _YTDLP_CACHE['cmd'] = _resolve_ytdlp()
    return _YTDLP_CACHE['cmd']


def _run_ytdlp_combined(url: str, timeout: int = 60) -> dict | None:
    """单次 yt-dlp 调用同时拿元数据和字幕。

    优势：单进程 spawn，节省 3-5s 启动开销。
    总超时 60s（之前 dump-json 12s + subtitle 90s = 102s）。

    Returns:
        dict: {'data': <元数据 dict>, 'subtitle': <字幕 dict|None>} 或 None
    """
    if not _get_ytdlp_cmd():
        return None
    import tempfile
    import shlex
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out_template = os.path.join(tmp, '%(id)s.%(ext)s')
            cmd = shlex.split(_get_ytdlp_cmd()) + [
                '--dump-json',           # metadata → stdout
                '--write-info-json',     # 也写 info.json 到 tmp（调试用）
                '--write-auto-sub',      # 拿自动生成字幕
                '--write-subs',          # 也拿手动上传字幕
                '--sub-langs', 'zh-Hans,zh-Hant,zh-CN,zh-TW,en,en-US,en-GB',
                '--sub-format', 'vtt',
                '--no-warnings',
                '--no-playlist',
                '--skip-download',
                '-o', out_template,
                url,
            ]
            # stdout/stderr 用临时文件，避免 PIPE 阻塞
            with tempfile.NamedTemporaryFile(mode='w+', suffix='.json', delete=False) as stdout_f:
                stdout_path = stdout_f.name
            with tempfile.NamedTemporaryFile(mode='w+', suffix='.log', delete=False) as stderr_f:
                stderr_path = stderr_f.name
            try:
                with open(stdout_path, 'w', encoding='utf-8') as out_f, open(stderr_path, 'w', encoding='utf-8') as err_f:
                    proc = subprocess.Popen(cmd, stdout=out_f, stderr=err_f, text=True)
                    try:
                        proc.wait(timeout=timeout)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        try:
                            proc.wait(timeout=1)
                        except subprocess.TimeoutExpired:
                            pass
                        print(f'[yt-dlp] combined 超时 ({timeout}s)', file=sys.stderr)
                        return None
                with open(stdout_path, 'r', encoding='utf-8', errors='ignore') as f:
                    stdout = f.read()
                with open(stderr_path, 'r', encoding='utf-8', errors='ignore') as f:
                    stderr = f.read()
            finally:
                for tp in [stdout_path, stderr_path]:
                    try:
                        os.unlink(tp)
                    except OSError:
                        pass
            if proc.returncode != 0:
                print(f'[yt-dlp] combined 失败 rc={proc.returncode}: {stderr[:200]}', file=sys.stderr)
                return None
            try:
                data = json.loads(stdout)
            except json.JSONDecodeError as e:
                print(f'[yt-dlp] JSON 解析失败: {e}', file=sys.stderr)
                return None

            # 在 tmp 里找 vtt 文件
            subtitle = None
            try:
                vtt_files = [f for f in os.listdir(tmp) if f.endswith('.vtt')]
                if vtt_files:
                    vtt_path = os.path.join(tmp, vtt_files[0])
                    with open(vtt_path, 'r', encoding='utf-8', errors='ignore') as vf:
                        vtt_content = vf.read()
                    parts = vtt_files[0].rsplit('.', 2)
                    lan = parts[1] if len(parts) >= 2 else 'unknown'
                    text = _parse_vtt_to_text(vtt_content)
                    if text:
                        subtitle = {'lan': lan, 'text': text}
            except Exception as e:
                print(f'[yt-dlp] 字幕解析失败: {e}', file=sys.stderr)
            return {'data': data, 'subtitle': subtitle}
    except Exception as e:
        print(f'[yt-dlp] combined 异常: {e}', file=sys.stderr)
        return None


def _parse_vtt_to_text(vtt_content: str) -> str:
    """轻量 WebVTT → 纯文本 parser。
    
    去除 WEBVTT header / 时间戳行 / cue 编号，保留 cue 文本并去重。
    """
    lines = vtt_content.splitlines()
    out = []
    in_cue = False
    for line in lines:
        s = line.strip()
        if not s:
            in_cue = False
            continue
        if s.startswith('WEBVTT') or s.startswith('NOTE'):
            continue
        if '-->' in s and '\n' not in s:  # 时间戳行
            in_cue = True
            continue
        if s.isdigit():  # cue 编号
            continue
        if in_cue:
            # 去除 <c.classname>...</c> 等样式标签
            import re as _re
            clean = re.sub(r'<[^>]+>', '', s)
            if clean and (not out or out[-1] != clean):  # 简单去重
                out.append(clean)
    return '\n'.join(out)


def fetch_youtube_noembed(url: str) -> dict | None:
    """noembed.com 公开代理拿 YouTube 基础元数据（无 yt-dlp 时的降级路径）。
    
    返回 {'title', 'author_name', 'author_url', 'thumbnail_url', 'provider_name'} 或 None。
    """
    try:
        r = safe_request(
            'GET', 'https://noembed.com/embed',
            params={'url': url},
            headers={'User-Agent': 'Mozilla/5.0 (compatible; url-extract/2.6)'},
            timeout=15,
        )
        d = r.json()
        if 'error' in d:
            return None
        return d
    except Exception as e:
        print(f'[noembed] 请求失败: {e}', file=sys.stderr)
        return None



def run_defuddle(url: str, format: str = 'json') -> dict | str | None:
    """
    调用 defuddle CLI 提取网页内容。

    Args:
        url: 目标网页 URL
        format: 输出格式，'json' 返回完整元数据+内容，'markdown' 返回纯 Markdown

    Returns:
        dict (format='json') 或 str (format='markdown')，失败返回 None
    """
    if not _get_defuddle_cmd()[0]:
        print(
            'WARN: defuddle 不可用（未安装且 auto-install 关闭）。'
            '安装方式: npm i -g defuddle',
            file=sys.stderr,
        )
        return None

    # 决定调用方式：npx defuddle / 直接 defuddle / 绝对路径
    cmd_basename = os.path.basename(_get_defuddle_cmd()[0]).lower()
    if cmd_basename == 'npx' or cmd_basename == 'npx.cmd':
        cmd_args = [_get_defuddle_cmd()[0], 'defuddle', 'parse', url]
    else:
        cmd_args = [_get_defuddle_cmd()[0], 'parse', url]

    if format == 'json':
        cmd_args.append('--json')
    elif format == 'markdown':
        cmd_args.append('--markdown')

    env = os.environ.copy()
    local_nm = _find_local_node_modules()
    if local_nm:
        env['NODE_PATH'] = local_nm

    # 修复：_DEFUDDLE_CWD/_DEFUDDLE_SHELL 未定义导致 NameError，
    # 改为从 _get_defuddle_cmd() 缓存解包
    _cmd, _shell, _cwd = _get_defuddle_cmd()

    try:
        result = subprocess.run(
            cmd_args,
            capture_output=True, text=True, timeout=30,
            encoding='utf-8', errors='replace',
            cwd=_cwd,
            env=env,
            shell=_shell,
        )
        if result.returncode != 0:
            print(
                f"WARN: defuddle CLI 失败 (exit={result.returncode}): "
                f"{result.stderr[:200]}",
                file=sys.stderr,
            )
            return None

        output = result.stdout.strip()
        if not output:
            return None

        if format == 'json':
            return json.loads(output)
        return output

    except subprocess.TimeoutExpired:
        print(f"WARN: defuddle CLI 超时 (URL: {url})", file=sys.stderr)
        return None
    except json.JSONDecodeError as e:
        print(f"WARN: defuddle JSON 解析失败: {e}", file=sys.stderr)
        return None
    except Exception as e:
        print(f"WARN: defuddle CLI 异常: {e}", file=sys.stderr)
        return None


# ============================================================
# URL 验证（防 SSRF + 协议白名单）
# ============================================================

# 禁止访问的地址（防止 SSRF 攻击云元数据 / 内网）
# 说明：除精确字符串外，validate_url 还会对主机做 IP 字面量归一化 +
# DNS 解析后私网段检查，覆盖 127.1 / 十进制 IP / IPv6 / DNS 重绑定 / 跳转等绕过。
_BLOCKED_HOSTS = {
    '127.0.0.1', 'localhost', '0.0.0.0',
    '169.254.169.254',  # AWS / GCP / Azure 云元数据服务
    '::1', '[::1]',
    'metadata.google.internal',  # GCP
}
_ALLOWED_SCHEMES = {'http', 'https'}


class URLError(Exception):
    """URL 解析/验证失败。"""
    pass


def _normalize_ip_literal(host: str):
    """尝试把主机名当作 IP 字面量归一化为 ip_address 对象。

    覆盖常见绕过写法：
      - 省略八位组：127.1 -> 127.0.0.1
      - 十进制：2130706433 -> 127.0.0.1
      - 十六进制：0x7f000001 -> 127.0.0.1
    无法解析时返回 None。
    """
    if not host:
        return None
    h = host.strip().strip('[]')
    # 标准点分十进制 / IPv6
    try:
        return ipaddress.ip_address(h)
    except ValueError:
        pass
    # 单段十进制（如 2130706433）
    if re.fullmatch(r'[0-9]+', h):
        try:
            return ipaddress.ip_address(int(h))
        except (ValueError, OverflowError):
            pass
    # 十六进制（如 0x7f000001）
    if re.fullmatch(r'0x[0-9a-fA-F]+', h):
        try:
            return ipaddress.ip_address(int(h, 16))
        except (ValueError, OverflowError):
            pass
    # 省略八位组：127.1 / 127.0.1
    if re.fullmatch(r'\d+(\.\d+){1,2}', h):
        parts = h.split('.')
        while len(parts) < 4:
            parts.append('0')
        try:
            return ipaddress.ip_address('.'.join(parts))
        except ValueError:
            pass
    return None


def _ip_is_blocked(ip_str: str) -> bool:
    """判断一个 IP 字符串是否属于应禁止的地址（私网/回环/链路本地/保留/组播）。"""
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return (
        ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_multicast
    )


_DNS_CACHE: dict = {}


def _resolve_host_ips(host: str):
    """解析主机名到 IP 列表；解析失败返回空列表（fail-soft，不阻断正常域名）。"""
    if host in _DNS_CACHE:
        return _DNS_CACHE[host]
    try:
        ips = [info[4][0] for info in socket.getaddrinfo(host, None)]
    except (socket.gaierror, UnicodeError, OSError):
        ips = []
    _DNS_CACHE[host] = ips
    return ips


def validate_url(url: str, resolve_dns: bool = True) -> str:
    """验证 URL 的协议和主机名，返回原 URL。

    规则：
      - 协议必须是 http/https（拒绝 file://、ftp:// 等）
      - 主机名必须存在
      - 主机名不能是精确黑名单（localhost / 元数据服务等）
      - 主机名若为 IP 字面量，禁止私网/回环/链路本地/保留地址
        （覆盖 127.1、十进制 2130706433、IPv6 等绕过写法）
      - 主机名解析后的任一 IP 不得为上述禁止地址（防 DNS 指向内网）
      - 主机名后缀为 .internal / .local / .localhost 亦禁止

    Raises:
        URLError: URL 不合法或命中 SSRF 规则时
    """
    parsed = urlparse(url)
    if parsed.scheme not in _ALLOWED_SCHEMES:
        raise URLError(f"不支持的协议: {parsed.scheme} (仅支持 http/https)")
    if not parsed.hostname:
        raise URLError(f"URL 缺少主机名: {url}")
    host = parsed.hostname.lower()

    # 1) 精确黑名单
    if host in _BLOCKED_HOSTS:
        raise URLError(f"禁止访问的地址: {host}")
    # 2) 内部域名后缀
    if host.endswith(('.internal', '.local', '.localhost')):
        raise URLError(f"禁止访问的内部域名: {host}")
    # 3) IP 字面量（归一化后检查）
    lit = _normalize_ip_literal(host)
    if lit is not None and _ip_is_blocked(str(lit)):
        raise URLError(f"禁止访问的地址: {host}")
    # 4) DNS 解析后私网段检查（fail-soft：解析失败不阻断）
    if resolve_dns:
        for ip in _resolve_host_ips(host):
            if _ip_is_blocked(ip):
                raise URLError(f"主机解析到禁止访问的地址: {host} -> {ip}")
    return url


# ============================================================
# 来源检测
# ============================================================

def detect_source(link: str) -> str:
    """检测链接类型：bilibili / github / weishi / webpage / youtube / xiaohongshu / douyin

    改用 urlparse 提取 hostname 做后缀/精确匹配，避免子串误判
    （如 youtube.com/watch?v=x&ref=github.com 不应被当作 github）。
    """
    try:
        host = (urlparse(link).hostname or '').lower()
    except Exception:
        host = ''
    s = link.strip().lower()

    # B站（含短链 b23.tv 与 BV 号）
    if host in ('bilibili.com', 'b23.tv') or host.endswith('.bilibili.com') \
            or re.search(r'BV[0-9A-Za-z]{10}', link):
        return 'bilibili'
    # YouTube（含 youtu.be 与子域）
    if host in ('youtube.com', 'youtu.be') or host.endswith(('.youtube.com', '.youtu.be')):
        return 'youtube'
    # 小红书
    if host in ('xiaohongshu.com', 'xhslink.com', 'xhslink.cn') or host.endswith(('.xiaohongshu.com', '.xhslink.com', '.xhslink.cn')):
        return 'xiaohongshu'
    # 抖音
    if host in ('douyin.com', 'iesdouyin.com') or host.endswith(('.douyin.com', '.iesdouyin.com')):
        return 'douyin'
    # 腾讯微视
    if host == 'weishi.qq.com' or (host == 'v.qq.com' and 'wx_tvplugin' in s):
        return 'weishi'
    # GitHub
    if host == 'github.com' or host.endswith('.github.com'):
        return 'github'
    return 'webpage'

# ============================================================
# B站 抽取
# ============================================================

def extract_bilibili(link: str) -> dict:
    """B站视频完整抽取。

    性能优化：tags / subtitle / replies 三个独立请求并行执行（ThreadPoolExecutor）。
    - 串行: 3×平均响应时间 = ~1.5-3s
    - 并行: max(3个响应时间) = ~0.5-1s
    """
    from concurrent.futures import ThreadPoolExecutor
    bvid = resolve_bvid(link)
    info = fetch_bili_video_info(bvid)
    aid = info.get('aid')
    cid = info.get('cid')

    # 三个独立请求并行（subtitle 需要 cid, replies 需要 aid, tags 只要 bvid）
    with ThreadPoolExecutor(max_workers=3) as pool:
        f_tags = pool.submit(fetch_bili_tags, bvid)
        f_subtitle = pool.submit(fetch_bili_subtitle, bvid, cid)
        f_replies = pool.submit(fetch_bili_top_replies, aid)
        tags = f_tags.result()
        subtitle = f_subtitle.result()
        replies = f_replies.result()

    stat = info.get('stat', {})

    return {
        'source': 'bilibili',
        'bvid': bvid,
        'aid': info.get('aid'),
        'cid': info.get('cid'),
        'title': info.get('title', ''),
        'desc': info.get('desc', ''),
        'owner': {
            'name': info.get('owner', {}).get('name', ''),
            'mid': info.get('owner', {}).get('mid', ''),
        },
        'pubdate': fmt_ts(info.get('pubdate', 0)),
        'duration_sec': info.get('duration', 0),
        'tags': tags,
        'stat': {
            'view': stat.get('view', 0),
            'like': stat.get('like', 0),
            'coin': stat.get('coin', 0),
            'favorite': stat.get('favorite', 0),
            'share': stat.get('share', 0),
            'reply': stat.get('reply', 0),
        },
        'pic': info.get('pic', ''),
        'url': f'https://www.bilibili.com/video/{bvid}',
        'subtitle': subtitle,
        'top_replies': replies,
    }

def resolve_bvid(link_or_bvid: str) -> str:
    s = link_or_bvid.strip()
    m = re.search(r'(BV[0-9A-Za-z]{10})', s)
    if m:
        return m.group(1)
    if 'b23.tv' in s or 'bilibili.com' in s:
        r = safe_request('GET', s, headers=HEADERS, timeout=15)
        m = re.search(r'(BV[0-9A-Za-z]{10})', r.url)
        if m:
            return m.group(1)
    raise URLError(f"无法解析BV号: {s}")

def fetch_bili_video_info(bvid: str) -> dict:
    """获取B站视频基本信息。失败时抛 BilibiliRiskControlError 或其它异常。"""
    d = _bili_get(
        'https://api.bilibili.com/x/web-interface/view',
        params={'bvid': bvid},
        bvid_or_aid=bvid,
    )
    if d.get('code') != 0:
        # 走到这里说明不是风控码（_bili_get 已处理风控），是其它业务错误
        raise BilibiliRiskControlError(d.get('code'), d.get('message', ''), bvid)
    return d['data']

def fetch_bili_tags(bvid: str) -> list:
    """获取B站视频标签。失败容错返回空列表。"""
    try:
        d = _bili_get(
            'https://api.bilibili.com/x/tag/archive/tags',
            params={'bvid': bvid},
            bvid_or_aid=bvid,
        )
        if d.get('code') == 0:
            return [t.get('tag_name') for t in d.get('data', [])]
    except Exception:
        # tags 是辅助信息，失败不影响主流程
        pass
    return []

# ============================================================
# OpenCLI 字幕 fallback（B站官方字幕不可用时）
# ============================================================
#
# 背景：B站官方字幕接口在没有登录态 / 风控 IP 下经常返回空或 412，
#      但桌面 OpenCLI（复用浏览器登录态）仍能读取自动字幕。
# 策略：仅在官方字幕不可用时尝试；失败不影响主流程。
# 关闭：BILI_OPENCLI_SUBTITLE=0；超时：BILI_OPENCLI_TIMEOUT（默认 60s）。
# 覆盖可执行文件：OPENCLI_BIN。

_OPENCLI_CACHE = {}


def _resolve_opencli() -> str:
    """解析 OpenCLI 入口；找不到时返回空字符串（不自动安装）。"""
    override = os.environ.get('OPENCLI_BIN')
    if override and os.path.isfile(override):
        return override
    return shutil.which('opencli') or shutil.which('opencli.cmd') or ''


def _get_opencli_cmd() -> str:
    """获取 OpenCLI 路径（首次调用时解析并缓存）。"""
    if 'cmd' not in _OPENCLI_CACHE:
        _OPENCLI_CACHE['cmd'] = _resolve_opencli()
    return _OPENCLI_CACHE['cmd']


def _opencli_invocation(exe: str, args: list) -> list:
    """Windows 的 npm shim 是 .cmd；.ps1 需要经 PowerShell 启动。"""
    lower = exe.lower()
    if lower.endswith(('.cmd', '.bat')):
        return [os.environ.get('COMSPEC', 'cmd.exe'), '/d', '/c', exe, *args]
    if lower.endswith('.ps1'):
        return ['powershell', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', exe, *args]
    return [exe, *args]


def _parse_opencli_subtitle_output(stdout: str) -> list:
    """解析 OpenCLI 字幕 JSON；容忍前置的更新提示等非 JSON 文本。"""
    text = (stdout or '').lstrip('\ufeff').strip()
    if not text:
        return []
    data = None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        starts = [i for i in (text.find('['), text.find('{')) if i >= 0]
        if not starts:
            return []
        start = min(starts)
        for closing in (']', '}'):
            end = text.rfind(closing)
            if end <= start:
                continue
            try:
                data = json.loads(text[start:end + 1])
                break
            except json.JSONDecodeError:
                continue
    if isinstance(data, dict):
        data = data.get('data') or data.get('items') or data.get('subtitles') or []
    if not isinstance(data, list):
        return []
    items = []
    for idx, item in enumerate(data, 1):
        if not isinstance(item, dict):
            continue
        content = str(item.get('content') or item.get('text') or '').strip()
        if not content:
            continue
        items.append({
            'index': item.get('index', idx),
            'from': item.get('from', ''),
            'to': item.get('to', ''),
            'content': content,
        })
    return items


def fetch_bili_subtitle_via_opencli(bvid: str, timeout: float | None = None) -> dict | None:
    """通过 OpenCLI 获取 B站自动字幕；不可用 / 失败时返回 None。"""
    if os.environ.get('BILI_OPENCLI_SUBTITLE', '1') == '0':
        return None
    exe = _get_opencli_cmd()
    if not exe:
        return None
    if timeout is None:
        try:
            timeout = float(os.environ.get('BILI_OPENCLI_TIMEOUT', '60'))
        except ValueError:
            timeout = 60.0
    cmd = _opencli_invocation(exe, ['bilibili', 'subtitle', bvid, '-f', 'json'])
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        print(f'[bilibili] OpenCLI 字幕超时 ({timeout:.0f}s)', file=sys.stderr)
        return None
    except Exception as e:
        print(f'[bilibili] OpenCLI 字幕调用失败: {e}', file=sys.stderr)
        return None
    if proc.returncode != 0:
        detail = (proc.stderr or '').strip()[:160]
        print(f'[bilibili] OpenCLI 字幕返回码 {proc.returncode}: {detail}', file=sys.stderr)
        return None
    items = _parse_opencli_subtitle_output(proc.stdout)
    if not items:
        print('[bilibili] OpenCLI 未返回可用字幕', file=sys.stderr)
        return None
    text = '\n'.join(item['content'] for item in items)
    print(f'[bilibili] OpenCLI 自动字幕：{len(items)} 段 / {len(text)} 字', file=sys.stderr)
    return {
        'available': True,
        'lan': 'B站自动字幕（OpenCLI）',
        'full_text': text,
        'items': items,
        'source': 'opencli-auto',
        'note': '字幕来自 OpenCLI 取得的 B站自动字幕，非 UP 主上传的官方字幕。',
    }


def fetch_bili_subtitle(bvid: str, cid: int) -> dict:
    """获取B站视频字幕；官方字幕不可用时尝试 OpenCLI 自动字幕。"""
    failure_note = ''
    try:
        d = _bili_get(
            'https://api.bilibili.com/x/player/wbi/v2',
            params={'bvid': bvid, 'cid': cid},
            bvid_or_aid=bvid,
        )
        subs = d.get('data', {}).get('subtitle', {}).get('subtitles', [])
        if subs:
            sub_url = subs[0].get('subtitle_url', '')
            if sub_url.startswith('//'):
                sub_url = 'https:' + sub_url
            elif not sub_url.startswith('http'):
                sub_url = 'https://' + sub_url
            # 字幕内容文件是 B站 CDN，普通 GET 即可（不需要 wbi 签名也不需要风控检测）
            sr = requests.get(sub_url, headers=HEADERS, timeout=15)
            sdata = sr.json()
            lines = [item.get('content', '') for item in sdata.get('body', [])]
            return {
                'available': True,
                'lan': subs[0].get('lan_doc', ''),
                'full_text': '\n'.join(lines),
                'source': 'bilibili-cc',
                'note': '字幕来自B站CC字幕接口',
            }
        failure_note = '该视频UP主未上传字幕，建议结合视频简介、标签及社区资料生成精华内容'
    except Exception as e:
        failure_note = f'字幕接口请求异常: {e}'

    fallback = fetch_bili_subtitle_via_opencli(bvid)
    if fallback:
        fallback['note'] = f"{fallback['note']}（官方字幕接口：{failure_note}）"
        return fallback
    return {'available': False, 'note': failure_note}

def fetch_bili_top_replies(aid: int, top_n: int = 3) -> list:
    """获取B站视频热门评论。失败容错返回空列表。"""
    try:
        d = _bili_get(
            'https://api.bilibili.com/x/v2/reply/main',
            params={'type': 1, 'oid': aid, 'mode': 3, 'next': 0, 'ps': 30},
            bvid_or_aid=str(aid),
        )
        if d.get('code') != 0:
            return []
        replies = d.get('data', {}).get('replies') or []
        replies.sort(key=lambda x: x.get('like', 0), reverse=True)
        result = []
        for rp in replies[:top_n]:
            item = {
                'uname': rp.get('member', {}).get('uname', ''),
                'mid': rp.get('member', {}).get('mid', ''),
                'like': rp.get('like', 0),
                'content': rp.get('content', {}).get('message', ''),
                'rcount': rp.get('rcount', 0),
                'ctime': rp.get('ctime', 0),
            }
            sub_replies = rp.get('replies') or []
            if sub_replies:
                sub_top = max(sub_replies, key=lambda x: x.get('like', 0))
                item['top_sub_reply'] = {
                    'uname': sub_top.get('member', {}).get('uname', ''),
                    'like': sub_top.get('like', 0),
                    'content': sub_top.get('content', {}).get('message', ''),
                }
            result.append(item)
        return result
    except Exception as e:
        print(f"WARN: 获取评论失败: {e}", file=sys.stderr)
        return []

# ============================================================
# GitHub 抽取
# ============================================================

def _fetch_github_readme(owner: str, repo: str) -> str:
    """抓取仓库 README 正文（base64 解码）；失败返回空串。

    有了 README 正文，提示词仓库这类「正文里全是模板」的仓库才能被提示词文档功能扫到。
    """
    import base64 as _b64
    try:
        r = requests.get(
            f'https://api.github.com/repos/{owner}/{repo}/readme',
            headers={'Accept': 'application/vnd.github.raw', 'User-Agent': 'WorkBuddy/2.0'},
            timeout=15,
        )
        if r.status_code != 200:
            return ''
        text = r.text or ''
        if 'base64' in r.headers.get('Content-Type', '') or text.startswith('{"'):
            try:
                data = r.json()
                return _b64.b64decode(data.get('content', '') or '').decode('utf-8', 'ignore')
            except Exception:
                return ''
        return text
    except Exception:
        return ''


def extract_github(link: str) -> dict:
    """GitHub仓库信息抽取（优先gh CLI → REST API → defuddle 三级降级）。"""
    parsed = parse_repo(link)
    owner, repo = parsed['owner'], parsed['repo']

    # 优先尝试 gh CLI
    try:
        result = subprocess.run(
            ['gh', 'repo', 'view', f'{owner}/{repo}',
             '--json', 'name,description,stargazerCount,forkCount,primaryLanguage,licenseInfo,repositoryTopics,createdAt,updatedAt,homepageUrl'],
            capture_output=True, text=True, timeout=20,
            encoding='utf-8', errors='replace',
        )
        if result.returncode == 0:
            d = json.loads(result.stdout)
            return {
                'source': 'github',
                'owner': owner,
                'repo': repo,
                'full_name': f'{owner}/{repo}',
                'title': f'{owner}/{repo}',
                'desc': d.get('description', ''),
                'stars': d.get('stargazerCount', 0),
                'forks': d.get('forkCount', 0),
                'language': d.get('primaryLanguage', {}).get('name', '') if isinstance(d.get('primaryLanguage'), dict) else '',
                'license': d.get('licenseInfo', {}).get('spdxId', '') if isinstance(d.get('licenseInfo'), dict) else '',
                'topics': [t.get('name', '') for t in d.get('repositoryTopics', [])] if isinstance(d.get('repositoryTopics'), list) else [],
                'created_at': d.get('createdAt', ''),
                'updated_at': d.get('updatedAt', ''),
                'url': link,
                'homepage': d.get('homepageUrl', ''),
                'note': '数据来源：gh CLI',
            }
    except Exception:
        pass

    # 降级到 GitHub REST API
    try:
        r = requests.get(
            f'https://api.github.com/repos/{owner}/{repo}',
            headers={'Accept': 'application/vnd.github+json', 'User-Agent': 'WorkBuddy/2.0'},
            timeout=15,
        )
        if r.status_code == 404:
            return {'source': 'github', 'owner': owner, 'repo': repo, 'full_name': f'{owner}/{repo}', 'title': f'{owner}/{repo}', 'error': '仓库不存在或为私有仓库', 'url': link}
        if r.status_code == 403:
            # API限流 → 降级到 defuddle
            dd_result = run_defuddle(link, 'json')
            if dd_result:
                return {
                    'source': 'github',
                    'owner': owner,
                    'repo': repo,
                    'full_name': f'{owner}/{repo}',
                    'title': dd_result.get('title', f'{owner}/{repo}'),
                    'desc': dd_result.get('description', ''),
                    'content_markdown': dd_result.get('contentMarkdown', ''),
                    'domain': dd_result.get('domain', 'github.com'),
                    'url': link,
                    'note': '数据来源：defuddle（GitHub API限流降级）',
                }
            return {'source': 'github', 'owner': owner, 'repo': repo, 'full_name': f'{owner}/{repo}', 'title': f'{owner}/{repo}', 'error': 'API限流，且 defuddle 也失败', 'url': link}
        d = r.json()
        return {
            'source': 'github',
            'owner': owner,
            'repo': repo,
            'full_name': d.get('full_name', f'{owner}/{repo}'),
            'title': d.get('full_name', f'{owner}/{repo}'),
            'desc': d.get('description', ''),
            'stars': d.get('stargazers_count', 0),
            'forks': d.get('forks_count', 0),
            'open_issues': d.get('open_issues_count', 0),
            'language': d.get('language', ''),
            'license': d.get('license', {}).get('spdx_id', '') if d.get('license') else '',
            'topics': d.get('topics', []),
            'created_at': d.get('created_at', ''),
            'updated_at': d.get('updated_at', ''),
            'pushed_at': d.get('pushed_at', ''),
            'url': d.get('html_url', link),
            'homepage': d.get('homepage', ''),
            'content_markdown': _fetch_github_readme(owner, repo),
            'note': '数据来源：GitHub REST API（含 README 正文）',
        }
    except Exception as e:
        # REST API 也失败 → defuddle 最后兜底
        dd_result = run_defuddle(link, 'json')
        if dd_result:
            return {
                'source': 'github',
                'owner': owner,
                'repo': repo,
                'full_name': f'{owner}/{repo}',
                'title': dd_result.get('title', f'{owner}/{repo}'),
                'desc': dd_result.get('description', ''),
                'content_markdown': dd_result.get('contentMarkdown', ''),
                'domain': dd_result.get('domain', 'github.com'),
                'url': link,
                'note': '数据来源：defuddle（API异常降级）',
            }
        return {'source': 'github', 'owner': owner, 'repo': repo, 'full_name': f'{owner}/{repo}', 'title': f'{owner}/{repo}', 'error': str(e), 'url': link, 'note': 'gh CLI/API/defuddle 全部失败，需人工补充'}

def parse_repo(url: str) -> dict:
    """从GitHub URL解析 owner/repo。"""
    m = re.search(r'github\.com/([^/]+)/([^/?#]+)', url)
    if m:
        repo = m.group(2)
        if repo.endswith('.git'):
            repo = repo[:-4]
        return {'owner': m.group(1), 'repo': repo}
    raise URLError(f"无法解析GitHub仓库地址: {url}")

# ============================================================
# 腾讯微视 抽取
# ============================================================

def extract_weishi(link: str) -> dict:
    """腾讯微视/腾讯视频微信插件视频抽取（降级方案——依赖WebSearch+defuddle补充）。"""
    vid = extract_weishi_vid(link)
    WX_HEADERS = {
        'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.42(0x18002a2f) NetType/WIFI Language/zh_CN',
        'Referer': 'https://mp.weixin.qq.com/',
    }

    title = ''
    author = ''
    share_count = 0
    note = ''

    try:
        r = safe_request('GET', link, headers=WX_HEADERS, timeout=20)
        html = r.text

        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html, 'html.parser')
        page_text = soup.get_text()
        text_lines = [l.strip() for l in page_text.splitlines() if l.strip()]

        # 找 @发布者
        author_m = re.search(r'@(\S{2,20})', page_text)
        if author_m:
            author = author_m.group(1)

        # 找分享数
        share_m = re.search(r'(\d{2,6})\s*分享', page_text)
        if share_m:
            share_count = int(share_m.group(1))

        # 找视频标题（过滤腾讯视频框架文本）
        bad_words = ['腾讯视频', '微信扫码', '客户端', '下载', '立即体验', '当前网络', '重试', 'VIP', '会员', '首页', '电视剧', '电影', '综艺']
        candidates = [l for l in text_lines if len(l) > 8 and not any(b in l for b in bad_words)]
        if candidates:
            title = max(candidates, key=len)[:200]

        if title:
            note = '数据从页面HTML解析，可能不完整。请结合 WebSearch 搜索 + defuddle 抓取公开报道补充内容。'
        else:
            note = '页面无法解析视频内容。必须通过 WebSearch 搜索同话题报道，再用 defuddle 抓取报道正文。'

    except Exception as e:
        note = f'页面抓取异常: {e}。必须通过 WebSearch 搜索 + defuddle 抓取补充内容。'

    return {
        'source': 'weishi',
        'vid': vid,
        'title': title,
        'author': author,
        'share_count': share_count,
        'url': link,
        'subtitle': {'available': False, 'note': '微视平台不支持字幕接口。'},
        'note': note,
    }

def extract_weishi_vid(link: str) -> str:
    m = re.search(r'/([a-z]\d{8,12}[a-z]{2})', link)
    if m:
        return m.group(1)
    return ''

# ============================================================
# YouTube 抽取
# ============================================================

def resolve_youtube_id(link: str) -> str:
    """从 YouTube URL 解析 video_id。"""
    m = re.search(r'(?:v=|youtu\.be/)([0-9A-Za-z_-]{11})', link)
    if m:
        return m.group(1)
    return ''


def extract_youtube(link: str) -> dict:
    """YouTube 视频抽取。

    优先级：
      1. yt-dlp (--dump-json) → 拿 title/channel/upload_date/view_count/like_count/description
      2. yt-dlp (--write-auto-sub) → 拿字幕 (zh-Hans > zh-Hant > en)
      3. yt-dlp 失败 → noembed.com 降级（仅 title/author/thumbnail）
    """
    video_id = resolve_youtube_id(link)
    if not video_id:
        return {'source': 'youtube', 'url': link, 'error': '无法解析 YouTube video_id', 'note': '请检查 URL 格式'}

    title = ''
    author = ''
    author_url = ''
    thumbnail = ''
    upload_date = ''
    view_count = 0
    like_count = 0
    duration_sec = 0
    description = ''
    source_note = ''

    # 路径 A: yt-dlp 合并调用（单进程同时拿元数据 + 字幕）
    combined = _run_ytdlp_combined(link)
    ytdlp_data = combined['data'] if combined else None
    subtitle_from_yt = combined['subtitle'] if combined else None
    ytdlp_available = bool(ytdlp_data)
    if ytdlp_data:
        title = ytdlp_data.get('title', '') or title
        author = ytdlp_data.get('channel', '') or ytdlp_data.get('uploader', '') or author
        author_url = ytdlp_data.get('channel_url', '') or author_url
        thumbnail = ytdlp_data.get('thumbnail', '') or thumbnail
        upload_date = ytdlp_data.get('upload_date', '') or upload_date
        view_count = ytdlp_data.get('view_count', 0) or 0
        like_count = ytdlp_data.get('like_count', 0) or 0
        duration_sec = ytdlp_data.get('duration', 0) or 0
        description = ytdlp_data.get('description', '') or description
        source_note = '数据来源：yt-dlp (--dump-json + --write-auto-sub 合并调用)'
    else:
        # 路径 B: noembed 降级
        noembed_data = fetch_youtube_noembed(link)
        if noembed_data:
            title = noembed_data.get('title', '') or title
            author = noembed_data.get('author_name', '') or author
            author_url = noembed_data.get('author_url', '') or author_url
            thumbnail = noembed_data.get('thumbnail_url', '') or thumbnail
            source_note = '数据来源：noembed.com（yt-dlp 不可用时的降级路径，无播放量/点赞/描述/字幕）'
        else:
            return {
                'source': 'youtube', 'url': link, 'video_id': video_id,
                'error': 'yt-dlp 不可用且 noembed.com 也失败',
                'note': '请检查网络或安装 yt-dlp（pip install yt-dlp）',
            }

    # 字幕（仅 yt-dlp 路径才有，noembed 不提供字幕）
    # _run_ytdlp_combined 已经在同一次进程内拿字幕了，不需要再次调用
    if subtitle_from_yt:
        subtitle = subtitle_from_yt
    elif ytdlp_available:
        subtitle = {'available': False, 'note': 'yt-dlp 抽取成功但未发现字幕轨道'}
    else:
        subtitle = {'available': False, 'note': '未尝试获取字幕（noembed 路径无字幕）'}

    return {
        'source': 'youtube',
        'video_id': video_id,
        'title': title,
        'url': f'https://www.youtube.com/watch?v={video_id}',
        'owner': {'name': author, 'url': author_url, 'mid': ''},
        'author': author,
        'channel_url': author_url,
        'thumbnail': thumbnail,
        'pic': thumbnail,
        'pubdate': _fmt_youtube_date(upload_date),
        'duration_sec': duration_sec,
        'view_count': view_count,
        'like_count': like_count,
        'stat': {'view': view_count, 'like': like_count},
        'desc': description,
        'description': description,
        'subtitle': subtitle,
        'note': source_note,
    }


def _fmt_youtube_date(upload_date: str) -> str:
    """yt-dlp upload_date 格式 YYYYMMDD → 'YYYY-MM-DD HH:MM:SS'."""
    if not upload_date or len(upload_date) != 8:
        return upload_date
    try:
        return f'{upload_date[:4]}-{upload_date[4:6]}-{upload_date[6:8]} 00:00:00'
    except Exception:
        return upload_date


# ============================================================
# 小红书 抽取
# ============================================================
#
# 两条抽取路径：
#   1. 元数据路径（轻量）：xhslink.cn 短链 → 重定向链 → 解析 item_id + 类型（无登录态）
#   2. 视频路径（完整）：视频笔记时，短链 deeplink HTML 含视频 CDN 直链 + 封面 URL，
#      下载 → ffmpeg 抽音 → apple-speech 转写 → 拿到完整视频转写文本
#
# 视频路径借鉴 2026-09-08 实测发现（短链重定向页 oia?deeplink=… query 里
# 完整携带 h264/h265 master_url + 签名参数，无需登录）。

# 视频下载上限（100MB），超过视为异常或录制长视频，避免磁盘爆掉
_XHS_VIDEO_MAX_BYTES = 100 * 1024 * 1024
# ffmpeg 抽音超时（秒），90s 视频大约 30s 完成，留 2x 余量
_XHS_FFMPEG_TIMEOUT = 60
# apple-speech 转写超时（秒），90s 视频大约 30s 完成，留 5x 余量
_XHS_TRANSCRIBE_TIMEOUT = 150


def resolve_xhs_url(link: str) -> dict:
    """从 xhslink.com 短链 / xiaohongshu.com 长链 解析 item_id + 类型。

    xhslink.com 走微信 OAuth 中转，redirect URL 含 xiaohongshu.com item path。
    返回 {'item_id': str, 'kind': 'video'|'note'|'unknown', 'canonical_url': str}。
    """
    item_id = ''
    kind = 'unknown'
    canonical_url = link

    def _extract_from_url(u: str):
        """从单个 URL 提取 (item_id, kind)，找到就返回 (id, kind) 否则 (None, None)。"""
        if not u:
            return None, None
        m = re.search(r'/(?:discovery|exploration)/item/([0-9a-f]{20,32})', u, re.I)
        if not m:
            return None, None
        iid = m.group(1)
        kind = 'unknown'
        m2 = re.search(r'[?&]type=(\w+)', u)
        if m2:
            kind = m2.group(1)
        return iid, kind

    # 1) 长链：直接匹配 link
    item_id, kind = _extract_from_url(link)
    if item_id:
        canonical_url = link
    else:
        # 2) 短链：xhslink.cn/o/xxx → 重定向链 → 找 xhs URL
        try:
            r = safe_request(
                'GET', link,
                headers={'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148 MicroMessenger/8.0.42(0x18002a2f) NetType/WIFI Language/zh_CN'},
                allow_redirects=True,
                timeout=10,
            )
            # 遍历所有 redirect URLs + final URL
            all_urls = [h.url for h in r.history] + [r.url]
            # 优先 Location header（如果存在）
            loc = r.headers.get('Location', '') or r.headers.get('location', '') or ''
            if loc:
                all_urls.insert(0, loc)
            for u in all_urls:
                # 处理 wechat 中转 URL：从 query string 的 redirect_uri 解码后再试
                if 'weixin.qq.com' in u and 'redirect_uri=' in u:
                    parsed = urllib.parse.urlparse(u)
                    qs = urllib.parse.parse_qs(parsed.query)
                    if 'redirect_uri' in qs:
                        decoded = urllib.parse.unquote(qs['redirect_uri'][0])
                        iid2, kind2 = _extract_from_url(decoded)
                        if iid2:
                            item_id, kind = iid2, kind2 or kind
                            canonical_url = decoded
                            break
                iid2, kind2 = _extract_from_url(u)
                if iid2:
                    item_id, kind = iid2, kind2 or kind
                    canonical_url = u
                    break
        except Exception:
            pass

    return {'item_id': item_id or '', 'kind': kind or 'unknown', 'canonical_url': canonical_url or link}


# ============================================================
# 小红书 视频 CDN → ASR 抽取链路（无需登录）
# ============================================================
#
# 关键发现（2026-09-08 实测）：xhslink.cn 短链重定向到 oia.xiaohongshu.com 时，
# URL query string 里 `oia?deeplink=` 参数是 URL-encoded JSON，携带完整视频元数据：
#   - h264/h265 master_url（带签名，无需登录就能下载）
#   - first_frame 封面图 URL
#   - author UID（appuid）
#   - 完整跳转 URL（含 xsec_token）
#
# 链路：短链 HTML → parse deeplink JSON → 拿 master_url → curl 下载 →
#      ffmpeg 抽 wav → apple-speech 转写（输出 ASR 原始文本）
#
# 限制：
#   - 仅适用于视频笔记（kind=='video'）；图文笔记无 CDN 链接
#   - ffmpeg 与 apple-speech 缺失时静默降级（标记 partial=True）
#   - 视频下载有 100MB 上限，避免爆磁盘
#   - 转写有 150s 超时，长视频可能截断


def _parse_xhs_deeplink(html_or_url: str) -> dict:
    """从短链重定向 HTML / deeplink URL 里抽视频 CDN + 封面 + 作者 UID。

    两条抽取路径（按优先级尝试）：
      1. iOS App deeplink 路径：oia?deeplink=... （URL-encoded JSON）
      2. Web 短链 HTML 路径：HTML 里直接含 sns-video-*.mp4?sign=... 和 sns-webpic-*.jpg
         （xhslink.cn 在桌面浏览器打开时返回的 SPA 页面）

    返回 dict：详见下方初始化。任何字段缺失不影响其他字段返回。
    """
    result = {
        'h264_url': '', 'h265_url': '', 'cover_url': '',
        'author_uid': '', 'item_url': '',
        'width': 0, 'height': 0,
    }
    html = html_or_url or ''
    if not html:
        return result

    # ========== 路径 1：iOS App oia?deeplink= 解析 ==========
    try:
        # 排除字符：HTML 标签边界（< >）+ 引号（" ' `）+ 空白 + &（query 分隔符）+ \\（JS 转义）
        m = re.search(r'oia\?deeplink=([^"\'`<>&\s\\]+)', html)
        if m:
            encoded = m.group(1)
            decoded = urllib.parse.unquote(encoded)
            parsed_q = urllib.parse.urlparse(decoded)
            qs = urllib.parse.parse_qs(parsed_q.query)
            inner = qs.get('h5VideoPreloadInfo', [None])[0]
            if inner:
                try:
                    data = json.loads(inner)
                except Exception:
                    try:
                        data = json.loads(urllib.parse.unquote(inner))
                    except Exception:
                        data = None
                if data:
                    _fill_xhs_result_from_video_dict(result, data, qs)
                    # 视频 URL 拿到即可提前返回（封面留作后续补充）
                    if result['h264_url']:
                        return result
    except Exception:
        pass

    # ========== 路径 2：Web 短链 HTML 直接搜索 CDN URL ==========
    # XHS web SPA 在 window.__INITIAL_STATE__ 里嵌入了完整 note JSON，
    # 其中视频 CDN URL 是明文（JSON 里的 / 写成 \u002F）。
    # 解码后正则匹配即可拿到 h264/h265 + cover。

    # 解码 JSON 转义字符：\" → ", \\ → \, \u002F → /
    unescaped = html.replace(r'\u002F', '/').replace(r'\/', '/').replace(r'\"', '"')
    # h264 master_url（路径段 /259/ 标记 h264，/309/ 标记 h265）
    h264_match = re.search(
        r'(https?://sns-video-[^"\'\s]+\.mp4\?sign=[^"\'\s&]+&t=[^"\'\s&]+)',
        unescaped,
    )
    h265_match = re.search(
        r'(https?://sns-video-[^"\'\s]+/309/[^"\'\s]+\.mp4\?sign=[^"\'\s&]+&t=[^"\'\s&]+)',
        unescaped,
    )
    if h264_match and '/259/' in h264_match.group(1):
        result['h264_url'] = h264_match.group(1)
    if h265_match:
        result['h265_url'] = h265_match.group(1)

    # cover（first_frame jpg）
    cover_match = re.search(
        r'(https?://sns-webpic-[^"\'\s]+!h5_1080jpg)',
        unescaped,
    )
    if not cover_match:
        cover_match = re.search(
            r'(https?://sns-webpic-[^"\'\s]+\.(?:jpg|jpeg|png))',
            unescaped,
        )
    if cover_match:
        result['cover_url'] = cover_match.group(1)

    # author_uid（userId 字段，取视频作者）
    user_match = re.search(r'"userId"\s*:\s*"([0-9a-f]{20,32})"', unescaped)
    if user_match:
        result['author_uid'] = user_match.group(1)

    return result


def _fill_xhs_result_from_video_dict(result: dict, data: dict, qs: dict) -> None:
    """从解析出的内层 JSON 填充 result（路径 1 专用）。

    result 必须包含 h264_url/h265_url/cover_url/author_uid/item_url/width/height 这 7 个 key。
    """
    vinfo = data.get('video_info_v2', {}) or {}
    media = vinfo.get('media', {}).get('stream', {})
    for codec in ('h264', 'h265'):
        arr = media.get(codec, [])
        if arr and isinstance(arr, list):
            first = arr[0] if isinstance(arr[0], dict) else {}
            url = first.get('master_url') or (first.get('backup_urls') or [None])[0]
            if url:
                result[f'{codec}_url'] = url
                result['width'] = int(first.get('width', 0) or 0)
                result['height'] = int(first.get('height', 0) or 0)

    first_frame = vinfo.get('image', {}).get('first_frame', '')
    if first_frame:
        result['cover_url'] = first_frame

    result['author_uid'] = data.get('appuid', '') or qs.get('appuid', [''])[0] or ''
    result['item_url'] = data.get('open_url', '') or qs.get('open_url', [''])[0] or ''


def _download_xhs_video(cdn_url: str, save_path: str, max_bytes: int = _XHS_VIDEO_MAX_BYTES) -> bool:
    """下载 XHS 视频/封面到本地，带大小限制。

    返回 True=成功，False=失败（网络错误 / 超大小 / HTTP 错误）。
    超大文件自动清理残留（先停止写入再删除，避免与未关闭的文件句柄冲突）。
    """
    if not cdn_url:
        return False
    over_limit = False
    try:
        with requests.get(
            cdn_url,
            headers={'User-Agent': _UA, 'Referer': 'https://www.xiaohongshu.com/'},
            stream=True,
            timeout=30,
        ) as r:
            r.raise_for_status()
            written = 0
            with open(save_path, 'wb') as f:
                for chunk in r.iter_content(chunk_size=64 * 1024):
                    if not chunk:
                        continue
                    written += len(chunk)
                    if written > max_bytes:
                        over_limit = True
                        break
                    f.write(chunk)
        # `with` 已退出，文件句柄已释放，此时再删除安全
        if over_limit:
            try:
                os.remove(save_path)
            except OSError:
                pass
            return False
        return os.path.exists(save_path) and os.path.getsize(save_path) > 0
    except Exception:
        # 异常路径也清理残留
        try:
            if os.path.exists(save_path):
                os.remove(save_path)
        except OSError:
            pass
        return False


def _ffmpeg_extract_audio(video_path: str, audio_path: str) -> bool:
    """ffmpeg 抽 wav（16kHz 单声道），apple-speech 兼容性最好。"""
    if not shutil.which('ffmpeg'):
        return False
    if not os.path.exists(video_path):
        return False
    try:
        result = subprocess.run(
            ['ffmpeg', '-y', '-i', video_path,
             '-vn', '-ac', '1', '-ar', '16000',
             '-f', 'wav', audio_path],
            capture_output=True, timeout=_XHS_FFMPEG_TIMEOUT,
        )
        return result.returncode == 0 and os.path.exists(audio_path)
    except Exception:
        return False


def _apple_speech_transcribe(audio_path: str, language: str = 'zh-CN') -> dict:
    """调 apple-speech CLI 转写音频（v2.6.1 起转用 xhs_asr.transcribe_with_fallback）。

    保留此函数仅为向后兼容外部脚本直接 import；新代码请用 xhs_asr 模块。

    返回结构：
        {
            'ok': bool, 'text': str,
            'segments': [{'substring': str, 'timestamp': float, ...}],
            'duration_seconds': float,
            'backend': 'apple-speech',
        }
    """
    try:
        from .xhs_asr import transcribe_with_fallback
        return transcribe_with_fallback(audio_path, language)
    except ImportError:
        return {'ok': False, 'error': 'xhs_asr module not available'}


def _try_xhs_video_cdn_pipeline(link: str, parsed: dict, save_dir: str = '') -> dict:
    """小红书视频 CDN→ASR 抽取主入口（负责暂存目录的建立与清理）。

    流程：
        1. safe_request 拿短链重定向 HTML
        2. _parse_xhs_deeplink 抽 CDN/封面/作者 UID
        3. 下载视频（h264 优先）+ 封面
        4. ffmpeg 抽 wav
        5. apple-speech 转写
        6. 组装 dict 返回（含 transcript/segments/cover_local/video_local）

    任意一步失败返回 {'ok': False, ...}；调用方决定是否 fallback。
    未传入 save_dir 时使用 mkdtemp：**失败会自动清理**（避免留下 100MB 半成品），
    成功则保留文件供取用；设 XHS_KEEP_MEDIA=1 可保留失败现场以便排查。
    """
    created_tmp = not save_dir
    if created_tmp:
        save_dir = tempfile.mkdtemp(prefix='xhs_video_')
    os.makedirs(save_dir, exist_ok=True)

    result = None
    try:
        result = _run_xhs_video_pipeline(link, parsed, save_dir)
        return result
    finally:
        ok = bool(result and result.get('ok'))
        if created_tmp and not ok and os.environ.get('XHS_KEEP_MEDIA', '0') != '1':
            shutil.rmtree(save_dir, ignore_errors=True)


def _run_xhs_video_pipeline(link: str, parsed: dict, save_dir: str) -> dict:
    item_id = parsed.get('item_id', '')
    canonical_url = parsed.get('canonical_url', link)

    # 文件名加 6 字符随机后缀，避免同一 save_dir 下并发调用或 item_id 为空时冲突
    suffix = hashlib.md5(f'{link}{time.time()}'.encode()).hexdigest()[:6]
    filename_base = f'xhs_{item_id or "video"}_{suffix}'

    # 1. 拿短链 HTML（已跳转到 oia.xiaohongshu.com）
    try:
        r = safe_request(
            'GET', link,
            headers={'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15'},
            allow_redirects=True,
            timeout=15,
        )
        html = r.text or ''
        # 最终 URL 也带上（很多场景 r.url 比 HTML 内容更直接）
        html += ' ' + (r.url or '')
    except Exception as e:
        return {'ok': False, 'stage': 'fetch_html', 'error': str(e)[:200]}

    # 2. parse deeplink
    info = _parse_xhs_deeplink(html)
    h264 = info.get('h264_url') or info.get('h265_url')
    cover = info.get('cover_url')
    if not h264:
        return {'ok': False, 'stage': 'parse_deeplink', 'error': 'CDN URL not found in deeplink', 'info': info}

    # 3. 下载视频 + 封面
    video_path = os.path.join(save_dir, f'{filename_base}.mp4')
    if not _download_xhs_video(h264, video_path):
        return {'ok': False, 'stage': 'download_video', 'error': f'video download failed: {h264[:80]}'}

    cover_path = ''
    if cover:
        cover_path = os.path.join(save_dir, f'{filename_base}.jpg')
        _download_xhs_video(cover, cover_path, max_bytes=5 * 1024 * 1024)  # 封面限 5MB

    # 4. ffmpeg 抽 wav
    audio_path = os.path.join(save_dir, f'{filename_base}.wav')
    if not _ffmpeg_extract_audio(video_path, audio_path):
        return {'ok': False, 'stage': 'ffmpeg', 'error': 'ffmpeg extract failed',
                'video_path': video_path, 'cover_path': cover_path}

    # 5. ASR 转写（v2.6.1：可插拔 backend，apple-speech → whisper → google-cloud）
    try:
        from .xhs_asr import transcribe_with_fallback, is_apple_platform
        asr = transcribe_with_fallback(audio_path)
    except ImportError:
        asr = {'ok': False, 'error': 'xhs_asr module not importable'}
    if not asr.get('ok'):
        return {'ok': False, 'stage': 'transcribe', 'error': asr.get('error'),
                'video_path': video_path, 'cover_path': cover_path, 'audio_path': audio_path}

    # 6. 组装返回
    return {
        'ok': True,
        'transcript': asr.get('text', ''),
        'transcript_segments': asr.get('segments', []),
        'transcript_duration_sec': asr.get('duration_seconds', 0),
        'asr_backend': asr.get('backend', 'unknown'),
        'is_apple_platform': is_apple_platform() if 'is_apple_platform' in dir() else False,
        'video_url': h264,
        'cover_url': cover,
        'author_uid': info.get('author_uid', ''),
        'item_url_with_token': info.get('item_url', ''),
        'width': info.get('width', 0),
        'height': info.get('height', 0),
        'video_local': video_path,
        'cover_local': cover_path,
        'audio_local': audio_path,
        'save_dir': save_dir,
    }


def _try_xhs_state_pipeline(url: str, save_dir: str = '') -> dict:
    """尝试从小红书 SPA 页面的 __INITIAL_STATE__ 免登录抽取笔记（2026-12 新增）。

    discovery 页面（分享链接带 xsec_token）虽然只是 SPA 外壳，但 __INITIAL_STATE__
    里带完整 noteData：标题 / 作者 / 互动数 / 封面 / 视频 CDN / **字幕轨 URL**。

    成功返回可并入 result 的字段 dict；任何环节失败返回 {}。
    """
    try:
        from . import xhs_state
    except Exception:
        return {}

    headers = {
        'User-Agent': (
            'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
            'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
        ),
        'Accept-Language': 'zh-CN,zh;q=0.9',
    }
    try:
        resp = safe_request('GET', url, headers=headers, timeout=20)
        html = resp.text or ''
    except Exception:
        return {}

    try:
        note = xhs_state.parse_initial_state(html)
    except Exception:
        return {}
    if not note:
        return {}

    ident = xhs_state.note_identity(note)
    streams = xhs_state.video_streams(note)
    interactions = xhs_state.note_interactions(note)
    images = xhs_state.note_images(note)

    out: dict = {
        'title': ident['title'],
        'desc': ident['desc'],
        'author': ident['author'],
        'author_uid': ident['author_uid'],
        'author_avatar': ident['author_avatar'],
        'illegal_info': ident['illegal_info'],
        'publish_ts_ms': ident['publish_ts_ms'],
        'update_ts_ms': ident['update_ts_ms'],
        'interact': interactions,
        'image_list': images,
        'cover_url': streams['cover_url'] or (images[0]['url'] if images else ''),
        'cover': streams['cover_url'] or (images[0]['url'] if images else ''),
        'video_url': streams['h264_url'] or streams['h265_url'],
        'h264_url': streams['h264_url'],
        'h265_url': streams['h265_url'],
        'duration_sec': streams['duration_sec'],
        'pipeline_status': 'state',
        'pipeline_stage': 'initial_state',
    }

    # 字幕轨 → 直接当转写用（平台字幕，省掉 ASR）
    transcript = ''
    segments: list = []
    subtitle_meta: dict = {}
    for track in xhs_state.subtitle_tracks(note):
        try:
            sub_resp = safe_request(
                'GET', track['url'],
                headers={'User-Agent': _UA, 'Referer': 'https://www.xiaohongshu.com/'},
                timeout=20,
            )
            text, segs = xhs_state.parse_srt(sub_resp.text or '')
        except Exception:
            continue
        if text:
            transcript, segments = text, segs
            subtitle_meta = {
                'available': True,
                'source': 'platform-subtitle',
                'lan': track['lang'],
                'note': f"小红书平台字幕轨（{track['group']}）",
            }
            break

    if transcript:
        out.update({
            'transcript': transcript,
            'transcript_segments': segments,
            'transcript_duration_sec': out['duration_sec'],
            'subtitle': subtitle_meta,
            'partial': False,
            'pipeline_status': 'state-subtitle',
            'pipeline_stage': 'subtitle',
            'note': (
                f'✅ 免登录抽取成功：SPA 状态含完整 noteData，平台字幕轨 {len(segments)} 段 / '
                f'{len(transcript)} 字（未使用 ASR）。'
            ),
        })
    elif ident['desc'] or images:
        out.update({
            'partial': False,
            'note': '✅ 免登录抽取成功：图文笔记的标题、正文描述与配图已取得（无字幕轨）。',
        })
    else:
        out.update({
            'partial': True,
            'note': '✅ 免登录抽取到笔记元数据（标题 / 互动数 / 封面），但未取得字幕轨或正文。',
        })
    return out


def extract_xiaohongshu(link: str, *, try_video_cdn: bool = True, save_dir: str = '') -> dict:
    """小红书笔记抽取（v2.6：支持视频笔记无登录态完整抽取）。

    路径选择：
      - kind == 'video' 且 try_video_cdn=True：尝试 CDN→ASR 链路，成功返回完整转写
      - 失败 / kind != 'video'：降级到 v2.5 行为（partial=True，强 note 提示）

    可通过环境变量 XHS_VIDEO_CDN=0 关闭视频链路（默认开启）。
    """
    if try_video_cdn and os.environ.get('XHS_VIDEO_CDN', '1') == '0':
        try_video_cdn = False

    parsed = resolve_xhs_url(link)
    item_id = parsed['item_id']
    canonical_url = parsed['canonical_url']
    kind = parsed['kind']

    base_result = {
        'source': 'xiaohongshu',
        'item_id': item_id,
        'kind': kind,
        'url': canonical_url or link,
        'title': '',
        'desc': '',
        'note': '',
        'partial': True,
    }

    # 路径 0（2026-12 新增）：SPA __INITIAL_STATE__ 免登录抽取（标题 / 互动数 / CDN / 平台字幕）
    state_url = canonical_url if 'xsec_token' in (canonical_url or '') else link
    state_result = _try_xhs_state_pipeline(state_url, save_dir=save_dir)
    if state_result:
        base_result.update(state_result)
        if base_result.get('transcript') or base_result.get('partial') is False:
            return base_result

    # 路径 1：视频笔记 + 启用 CDN 链路 → 尝试 ASR
    if try_video_cdn and kind == 'video' and item_id:
        pipeline = _try_xhs_video_cdn_pipeline(link, parsed, save_dir=save_dir)
        if pipeline.get('ok'):
            transcript = pipeline.get('transcript', '').strip()
            segments = pipeline.get('transcript_segments', []) or []
            duration = int(pipeline.get('transcript_duration_sec', 0) or 0)

            # title / desc 都用转写文本（XHS deeplink 不带 title）
            base_result.update({
                'title': transcript[:80] + ('…' if len(transcript) > 80 else '') if transcript else '',
                'desc': transcript,
                'transcript': transcript,
                'transcript_segments': segments,
                'duration_sec': duration,
                'cover': pipeline.get('cover_local', '') or pipeline.get('cover_url', ''),
                'cover_url': pipeline.get('cover_url', ''),
                'video_url': pipeline.get('video_url', ''),
                'author_uid': pipeline.get('author_uid', ''),
                'item_url_with_token': pipeline.get('item_url_with_token', ''),
                'pipeline_status': 'success',
                'pipeline_stage': 'transcribe',
                'pipeline_save_dir': pipeline.get('save_dir', ''),
                'pipeline_files': {
                    'video': pipeline.get('video_local', ''),
                    'audio': pipeline.get('audio_local', ''),
                    'cover': pipeline.get('cover_local', ''),
                },
                'note': (
                    f'✅ 视频转写成功（CDN→ASR 链路，{len(transcript)} 字 / {len(segments)} 个时间分段）。'
                    f'ASR backend: {pipeline.get("asr_backend", "unknown")}。'
                    f'文件保存在 `{pipeline.get("save_dir", "")}`。'
                ),
                'asr_backend': pipeline.get('asr_backend', 'unknown'),
                'is_apple_platform': pipeline.get('is_apple_platform', False),
                'partial': False,
            })
            return base_result
        else:
            # 链路失败，note 里记录失败原因（不影响降级）
            base_result['pipeline_status'] = 'failed'
            base_result['pipeline_stage'] = pipeline.get('stage', '')
            base_result['pipeline_error'] = pipeline.get('error', '')

    # 路径 2：降级（v2.5 行为）
    note_parts = [
        '⚠️ 小红书需要登录态才能获取内容。'
        '沙箱 / 无 cookie 环境只能拿到 item_id，无法获取笔记文字/图片/视频元数据。',
    ]
    if base_result.get('pipeline_stage'):
        note_parts.append(
            f'**视频 CDN→ASR 链路尝试失败**（stage=`{base_result["pipeline_stage"]}`，'
            f'error=`{base_result.get("pipeline_error", "")[:120]}`）。'
        )
    note_parts.append(
        '**建议：复制笔记标题到 WebSearch 搜索，用 defuddle 抓取第三方报道补充内容。**'
    )
    if not item_id:
        note_parts.insert(0, '⚠️ 无法解析小红书 item_id（短链可能需要先在微信内打开一次）。')

    base_result['note'] = '\n'.join(note_parts)
    return base_result


# ============================================================
# 抖音 抽取（降级方案）
# ============================================================

def resolve_douyin_url(link: str) -> dict:
    """从 v.douyin.com 短链 / douyin.com / iesdouyin.com 长链解析 video_id。"""
    video_id = ''
    canonical_url = link

    # 长链: douyin.com/video/<id> 或 modal_id=<id>
    m = re.search(r'/video/(\d{15,20})', link)
    if m:
        video_id = m.group(1)
    else:
        m2 = re.search(r'modal_id=(\d{15,20})', link)
        if m2:
            video_id = m2.group(1)

    if not video_id:
        # 短链: v.douyin.com/<hashcode> → 302 重定向拿 video_id
        # HEAD 可能被部分站点拒绝，失败时回退 GET；两者都走 safe_request 的逐跳校验。
        try:
            try:
                r = safe_request(
                    'HEAD', link,
                    headers={'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148'},
                    timeout=10,
                )
            except Exception:
                r = safe_request(
                    'GET', link,
                    headers={'User-Agent': 'Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Mobile/15E148'},
                    timeout=10,
                )
            final = r.url
            m3 = re.search(r'/video/(\d{15,20})', final)
            if m3:
                video_id = m3.group(1)
                canonical_url = final
            else:
                m4 = re.search(r'modal_id=(\d{15,20})', final)
                if m4:
                    video_id = m4.group(1)
                    canonical_url = final
        except Exception:
            pass

    return {'video_id': video_id, 'canonical_url': canonical_url}


def extract_douyin(link: str) -> dict:
    """抖音视频抽取（降级方案）。

    现实：抖音同样需要 App 内置 UA / X-Sign 签名才能拿到内容。
    沙箱/无 cookie 只能拿到 video_id，无标题/描述/视频流。
    """
    parsed = resolve_douyin_url(link)
    video_id = parsed['video_id']
    canonical_url = parsed['canonical_url']

    note = (
        '⚠️ 抖音需要 App 内置 UA + X-Sign 签名才能获取内容。沙箱/无签名环境只能拿到 video_id，'
        '无法获取视频元数据。'
        '**建议：复制视频标题到 WebSearch 搜索，用 defuddle 抓取第三方报道补充内容。**'
    )
    if not video_id:
        note = '⚠️ 无法解析抖音 video_id（短链可能需要先在抖音 App 内打开一次）。' + note

    return {
        'source': 'douyin',
        'video_id': video_id,
        'url': canonical_url or link,
        'title': '',
        'desc': '',
        'note': note,
        'partial': True,
    }



# ============================================================
# 通用网页 抽取（defuddle 替代 WebFetch）
# ============================================================

_WECHAT_BROWSER_ENABLED = True


def _wechat_page(link: str) -> dict:
    """微信公众号文章：浏览器渲染取正文（直连会被「环境异常」验证页拦截）。

    返回网页源同构的 dict；渲染失败返回 {}。
    """
    if not _WECHAT_BROWSER_ENABLED:
        return {}
    if os.environ.get('WECHAT_BROWSER', '1') == '0':
        return {}
    try:
        from . import wechat
    except Exception:
        return {}
    if not wechat.is_wechat_url(link):
        return {}
    if not wechat.browser_available():
        print("[WECHAT] 未安装 playwright，跳过浏览器渲染路径", file=sys.stderr)
        return {}
    data = wechat.render_wechat(link)
    if not data or not data.get('content_markdown'):
        return {}
    body = data.get('content_markdown', '')
    return {
        'source': 'webpage',
        'title': data.get('title', ''),
        'desc': body[:200],
        'author': data.get('author', ''),
        'domain': urlparse(link).netloc,
        'language': 'zh',
        'published': data.get('publish_time', ''),
        'site': '微信公众号 · ' + (data.get('account', '') or data.get('author', '')),
        'word_count': len(body),
        'content_markdown': body,
        'url': link,
        'image_list': data.get('images', []) or [],
        'rendered': True,
        'subtitle': {'available': False, 'note': '公众号文章正文由浏览器渲染取得（直连会返回「环境异常」验证页）。'},
        'note': '数据来源：浏览器渲染（Playwright + Chromium）；mp.weixin.qq.com 直连请求会被「环境异常」验证页拦截。',
    }


def extract_webpage(link: str) -> dict:
    """
    通用网页完整抽取——公众号文章走浏览器渲染，其余优先 defuddle CLI，
    defuddle 失败时降级到 requests+正则提取 meta 信息。

    defuddle 优势：
    - 本地算法提取，无 AI 模型开销，速度更快
    - 自动去除侧栏/广告/页脚/导航等噪音，输出更干净
    - 同时返回 contentMarkdown 和元数据，一步到位
    - 节省 ~50-70% token（相比 WebFetch 返回的含噪音 markdown）
    """
    # 微信公众号文章：先试浏览器渲染（defuddle/requests 拿不到正文）
    wx = _wechat_page(link)
    if wx:
        return wx

    # 优先 defuddle CLI（一步提取完整内容）
    dd_result = run_defuddle(link, 'json')
    if dd_result and dd_result.get('contentMarkdown'):
        return {
            'source': 'webpage',
            'title': dd_result.get('title', ''),
            'desc': dd_result.get('description', ''),
            'author': dd_result.get('author', ''),
            'domain': dd_result.get('domain', urlparse(link).netloc),
            'language': dd_result.get('language', ''),
            'published': dd_result.get('published', ''),
            'site': dd_result.get('site', ''),
            'word_count': dd_result.get('wordCount', 0),
            'content_markdown': dd_result.get('contentMarkdown', ''),
            'url': link,
            'subtitle': {'available': False, 'note': '网页内容由 defuddle 提取，已清洗为干净 Markdown。'},
            'note': '数据来源：defuddle CLI（本地提取，含完整正文+元数据）',
        }

    # defuddle 失败 → 降级到 requests+正则（仅提取 meta）
    print("WARN: defuddle 提取失败，降级到 requests meta 提取", file=sys.stderr)
    try:
        # 通用网页请求用 BASE_HEADERS（不带 B站 Referer，避免被跨源拒）
        r = safe_request('GET', link, headers=BASE_HEADERS, allow_redirects=True, timeout=15)
        html = r.text

        title = ''
        title_m = re.search(r'<title>([^<]+)</title>', html, re.IGNORECASE)
        if title_m:
            title = title_m.group(1).strip()

        desc = ''
        desc_m = re.search(r'<meta\s+name=["\']description["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
        if not desc_m:
            desc_m = re.search(r'<meta\s+property=["\']og:description["\']\s+content=["\']([^"\']+)["\']', html, re.IGNORECASE)
        if desc_m:
            desc = desc_m.group(1)

        domain = urlparse(r.url).netloc

        return {
            'source': 'webpage',
            'title': title,
            'desc': desc,
            'domain': domain,
            'url': r.url,
            'subtitle': {'available': False, 'note': 'defuddle 和 requests 均未能提取正文，需手动补充。'},
            'note': 'defuddle 提取失败，仅提取了页面 meta 信息。建议检查链接有效性或手动补充内容。',
        }
    except Exception as e:
        return {
            'source': 'webpage',
            'url': link,
            'error': str(e),
            'note': 'defuddle 和 requests 均失败。请检查链接是否有效。',
        }

# ============================================================
# 工具函数
# ============================================================

def fmt_ts(ts: int) -> str:
    try:
        return datetime.fromtimestamp(ts, tz=CST).strftime('%Y-%m-%d %H:%M:%S')
    except Exception:
        return str(ts)

# ============================================================
# 主入口
# ============================================================

class SourceError(Exception):
    """来源抽取失败的结构化错误（便于 Agent / 调用方机读错误码）。

    - source: 出错的来源名（bilibili / youtube / ...）
    - code:    机器可读错误码，如 E_EXTRACT_FAILED / E_DEP_MISSING / E_RISK /
               E_TRANSIENT / E_NETWORK
    - cause:   原始异常（若有）
    """

    def __init__(self, source: str, code: str, message: str, cause: Exception | None = None):
        self.source = source
        self.code = code
        self.cause = cause
        super().__init__(f"[{code}] ({source}) {message}")


def extract(link: str) -> dict:
    """自动检测来源并抽取。"""
    # 安全防护：作为库调用时也要经过 SSRF 校验（CLI 路径在 main 中已校验）
    validate_url(link)
    source = detect_source(link)
    print(f"[检测] 来源类型: {source}", file=sys.stderr)

    try:
        if source == 'bilibili':
            return extract_bilibili(link)
        elif source == 'github':
            return extract_github(link)
        elif source == 'weishi':
            return extract_weishi(link)
        elif source == 'youtube':
            return extract_youtube(link)
        elif source == 'xiaohongshu':
            return extract_xiaohongshu(link)
        elif source == 'douyin':
            return extract_douyin(link)
        else:
            return extract_webpage(link)
    except SourceError:
        # 已是结构化错误，原样上抛
        raise
    except BilibiliRiskControlError as e:
        raise SourceError(source, "E_RISK", str(e), cause=e)
    except BilibiliTransientError as e:
        raise SourceError(source, "E_TRANSIENT", str(e), cause=e)
    except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as e:
        raise SourceError(source, "E_NETWORK", f"{type(e).__name__}: {e}", cause=e)
    except Exception as e:
        # 将任意未捕获异常统一包装为 SourceError，便于调用方机读
        raise SourceError(source, "E_EXTRACT_FAILED", f"{type(e).__name__}: {e}", cause=e)

_IMA_CLIENT = None


def _get_ima_client():
    """获取 ima_client 模块（首次调用时加载并缓存）。

    直接 import ima_client（同目录），避免 importlib.util 动态加载绕开 Python 模块系统。
    之前用 importlib.util.spec_from_file_location 每次都重新 exec_module，慢且无法 mock。
    """
    global _IMA_CLIENT
    if _IMA_CLIENT is None:
        from . import ima_client
        _IMA_CLIENT = ima_client
    return _IMA_CLIENT


def _upload_to_ima(data: dict, kb_name: str, source_url: str):
    """将抽取结果作为 URL 导入 IMA 知识库。"""
    ima = _get_ima_client()

    # 查找目标知识库
    print(f"[IMA] 正在查找知识库「{kb_name}」...", file=sys.stderr)
    kb = ima.find_kb_by_name(kb_name)
    if not kb:
        print(f"[IMA] 错误：未找到知识库「{kb_name}」，请检查名称是否正确。", file=sys.stderr)
        return False

    kb_id = kb["id"]

    # 导入 URL
    print(f"[IMA] 正在导入到知识库「{kb_name}」...", file=sys.stderr)
    try:
        resp = ima.import_url(kb_id, [source_url])
        if resp.get("code") == 0:
            results = resp.get("data", {}).get("results", {})
            for url, r in results.items():
                if r.get("ret_code") == 0:
                    print(f"[IMA] ✅ 已导入: {url}", file=sys.stderr)
                else:
                    print(f"[IMA] ⚠️ 导入失败: {url} — {r.get('msg', '未知错误')}", file=sys.stderr)
            return True
        else:
            print(f"[IMA] 错误: {resp.get('msg', '未知错误')}", file=sys.stderr)
            return False
    except Exception as e:
        print(f"[IMA] 错误: {e}", file=sys.stderr)
        return False


# ---------------------------------------------------------------------------
# 知识库写入抽象（KnowledgeSink）
# 目标：IMA 不再是单点故障——可配置多个 sink，任一成功即视为写入成功；
#       新增零依赖的「本地 Markdown 后备」，防止 IMA 凭证/网络异常时数据丢失。
# ---------------------------------------------------------------------------

class KnowledgeSink(Protocol):
    """知识库写入目标协议。"""
    name: str

    def upload(self, data: dict, source_url: str, md_path: str = "") -> bool:
        """写入成功返回 True。"""
        ...


class IMARawSink:
    """IMA「RAW」知识库 Markdown 上传（对应 --ima-raw）。"""
    name = "IMA-RAW"

    def upload(self, data: dict, source_url: str, md_path: str = "") -> bool:
        return bool(_upload_to_ima_raw(data, source_url, md_path))


class IMAUrlSink:
    """IMA 指定知识库 URL 导入（对应 --upload-ima --ima-kb）。"""
    name = "IMA-URL"

    def __init__(self, kb_name: str):
        self.kb_name = kb_name

    def upload(self, data: dict, source_url: str, md_path: str = "") -> bool:
        return bool(_upload_to_ima(data, self.kb_name, source_url))


class LocalMarkdownSink:
    """零依赖本地 Markdown 后备：将结果写入本地目录，防止 IMA 单点故障。"""
    name = "LocalMarkdown"

    def __init__(self, out_dir: str):
        self.out_dir = out_dir

    def upload(self, data: dict, source_url: str, md_path: str = "") -> bool:
        try:
            os.makedirs(self.out_dir, exist_ok=True)
            title = data.get("title", "") or data.get("full_name", "extract")
            safe = _sanitize_filename(title)
            # v2.7：精简版加后缀，避免与完整版同名互相覆盖
            if data.get("refined"):
                safe += "_refined" if data.get("lang") == "en" else "_精炼"
            elif data.get("concise"):
                safe += "_concise" if data.get("lang") == "en" else "_精简"
            path = os.path.join(self.out_dir, f"{safe}.md")
            if md_path and os.path.isfile(md_path):
                with open(md_path, "r", encoding="utf-8") as f:
                    content = f.read()
            else:
                content = _build_markdown_content(data)
            _validate_final_markdown(content, data)
            with open(path, "w", encoding="utf-8") as f:
                f.write(content)
            print(f"[LocalMarkdown] ✅ 已写入本地 Markdown: {path}", file=sys.stderr)
            return True
        except Exception as e:
            print(f"[LocalMarkdown] ❌ 写入失败: {e}", file=sys.stderr)
            return False


def _build_sinks(args) -> list:
    """根据 CLI 参数构建 sink 列表（按优先级排序）。返回空列表表示参数有误。"""
    sinks: list = []
    if args.upload_ima:
        if not args.ima_kb:
            print("[upload] 错误: 请用 --ima-kb 指定目标知识库名称。", file=sys.stderr)
            return []
        sinks.append(IMAUrlSink(args.ima_kb.strip()))
    if args.ima_raw:
        sinks.append(IMARawSink())
    if args.local_out:
        sinks.append(LocalMarkdownSink(args.local_out))
    return sinks


def _run_sinks(sinks: list, data: dict, source_url: str, md_path: str = "") -> bool:
    """依次尝试每个 sink；任一成功即返回 True；全失败返回 False。"""
    if not sinks:
        return True  # 无 sink 配置视为成功（无需写入）
    any_ok = False
    failed = []
    for sink in sinks:
        try:
            if sink.upload(data, source_url, md_path):
                any_ok = True
                print(f"[upload] ✅ 写入成功: {sink.name}", file=sys.stderr)
            else:
                failed.append(sink.name)
        except Exception as e:
            failed.append(f"{sink.name}:{e}")
            print(f"[upload] ⚠️ {sink.name} 异常: {e}", file=sys.stderr)
    if failed:
        print(f"[upload] ⚠️ 以下目标写入失败: {', '.join(failed)}", file=sys.stderr)
    return any_ok


def _build_context_for_source(data: dict) -> dict:
    """
    把抽取结果按来源归整为模板可直接用的 context。
    模板在 templates/<source>.md.j2，渲染时仅关心模板里出现的字段。

    v2.7 新增 concise：True 时模板只输出「内容主体 + 重要声明」，
    省略概览表 / 评论 / 参考资料等其余章节。
    """
    source = data.get('source', '')
    title = data.get('title', '') or data.get('full_name', '') or '未命名'
    duration_sec = int(data.get('duration_sec', 0) or 0)
    lang = data.get('lang', 'zh')
    return {
        'source': source,
        'lang': lang,
        'concise': bool(data.get('concise', False)),
        'refined': bool(data.get('refined', False)),
        'title': title,
        'url': data.get('url', ''),
        'version': data.get('version', __version__),
        'owner': data.get('owner', {}) or {},
        'bvid': data.get('bvid', ''),
        'pubdate': data.get('pubdate', ''),
        'duration_min': duration_sec // 60,
        'duration_sec': duration_sec % 60,
        'tags': data.get('tags', []) or [],
        'stat': data.get('stat', {}) or {},
        'desc': data.get('desc', '') or data.get('description', ''),
        'subtitle': data.get('subtitle', {}) or {'available': False},
        'top_replies': data.get('top_replies', []) or [],
        'full_name': data.get('full_name', ''),
        'homepage': data.get('homepage', ''),
        'stars': data.get('stars'),
        'forks': data.get('forks'),
        'language': data.get('language', ''),
        'license': data.get('license', ''),
        'topics': data.get('topics', []) or [],
        'created_at': data.get('created_at', ''),
        'updated_at': data.get('updated_at', ''),
        'author': data.get('author', ''),
        'domain': data.get('domain', ''),
        'published': data.get('published', ''),
        'word_count': data.get('word_count', 0),
        'content_markdown': data.get('content_markdown', ''),
        'note': data.get('note', ''),
        'disclaimer': _build_source_disclaimer(data, lang),
        'share_count': data.get('share_count', 0),
        # issue #4 新增: xhs / douyin / youtube 专用字段
        'item_id': data.get('item_id', '') or '',
        'kind': data.get('kind', 'unknown') or 'unknown',
        'video_id': data.get('video_id', '') or '',
        'channel_url': data.get('channel_url', '') or '',
        'thumbnail': data.get('thumbnail', '') or data.get('pic', '') or '',
        'view_count': data.get('view_count', 0) or 0,
        'like_count': data.get('like_count', 0) or 0,
        'description': data.get('description', '') or data.get('desc', '') or '',
        'partial': data.get('partial', False),
        # XHS v2.6 视频 CDN→ASR 链路专用字段
        'transcript': data.get('transcript', '') or '',
        'transcript_segments': data.get('transcript_segments', []) or [],
        'cover': data.get('cover', '') or data.get('cover_url', '') or '',
        'cover_url': data.get('cover_url', '') or '',
        'video_url': data.get('video_url', '') or '',
        'author_uid': data.get('author_uid', '') or '',
        'item_url_with_token': data.get('item_url_with_token', '') or '',
        'pipeline_status': data.get('pipeline_status', '') or '',
        'pipeline_stage': data.get('pipeline_stage', '') or '',
        'pipeline_error': data.get('pipeline_error', '') or '',
        'pipeline_files': data.get('pipeline_files', {}) or {},
        'asr_backend': data.get('asr_backend', '') or '',
        'is_apple_platform': data.get('is_apple_platform', False),
        # XHS 2026-12：SPA __INITIAL_STATE__ 免登录抽取字段
        'interact': data.get('interact', {}) or {},
        'illegal_info': data.get('illegal_info', '') or '',
        'publish_ts_ms': data.get('publish_ts_ms', 0) or 0,
        'update_ts_ms': data.get('update_ts_ms', 0) or 0,
        'h264_url': data.get('h264_url', '') or '',
        'h265_url': data.get('h265_url', '') or '',
        'image_list': data.get('image_list', []) or [],
        'rendered': data.get('rendered', False),
        'site_name': data.get('site', '') or '',
        'author_avatar': data.get('author_avatar', '') or '',
    }


_STRUCTURED_DRAFT_MARKERS = (
    "TODO(结构化叙述)",
    "原文锚点（写完此节后请删除本块）",
)


def _split_markdown_row(line: str) -> list:
    """Split a Markdown table row on unescaped pipes."""
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    cells = []
    buf = []
    escaped = False
    for ch in s:
        if escaped:
            buf.append(ch)
            escaped = False
        elif ch == "\\":
            buf.append(ch)
            escaped = True
        elif ch == "|":
            cells.append("".join(buf).strip())
            buf = []
        else:
            buf.append(ch)
    cells.append("".join(buf).strip())
    return cells


def _markdown_table_errors(content: str) -> list:
    errors = []
    lines = content.splitlines()
    in_fence = False
    i = 0
    while i < len(lines):
        stripped = lines[i].strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            i += 1
            continue
        if in_fence:
            i += 1
            continue
        if stripped.startswith("|") and i + 1 < len(lines):
            sep_cells = _split_markdown_row(lines[i + 1])
            is_sep = bool(sep_cells) and all(re.fullmatch(r":?-{3,}:?", c) for c in sep_cells)
            if is_sep:
                header_cells = _split_markdown_row(lines[i])
                if len(header_cells) != len(sep_cells):
                    errors.append(f"table header/separator column mismatch at line {i + 1}")
                j = i + 2
                while j < len(lines) and lines[j].strip().startswith("|"):
                    row_cells = _split_markdown_row(lines[j])
                    if len(row_cells) != len(header_cells):
                        errors.append(
                            f"table row column mismatch at line {j + 1}: "
                            f"{len(row_cells)} != {len(header_cells)}"
                        )
                    j += 1
                i = j
                continue
        i += 1
    return errors


def _empty_section_errors(content: str) -> list:
    errors = []
    lines = content.splitlines()
    in_fence = False
    current = None
    has_body = False
    for idx, line in enumerate(lines, 1):
        stripped = line.strip()
        if stripped.startswith("```"):
            in_fence = not in_fence
            if current is not None and stripped:
                has_body = True
            continue
        if in_fence:
            if current is not None and stripped:
                has_body = True
            continue
        if line.startswith("## "):
            if current is not None and not has_body:
                errors.append(f"empty section at line {current[0]}: {current[1]}")
            current = (idx, line[3:].strip())
            has_body = False
            continue
        if current is not None and stripped and not stripped.startswith("#"):
            has_body = True
    if current is not None and not has_body:
        errors.append(f"empty section at line {current[0]}: {current[1]}")
    return errors


def _source_claim_errors(content: str, data: dict | None) -> list:
    if not isinstance(data, dict):
        return []
    errors = []
    source = data.get("source", "")
    subtitle = data.get("subtitle") or {}
    if not isinstance(subtitle, dict):
        subtitle = {}
    header = "\n".join(line for line in content.splitlines() if line.lstrip().startswith(">"))

    if source in {"github", "webpage"}:
        for marker in ("字幕来源", "UP主", "视频时长"):
            if marker in header:
                errors.append(f"non-video source contains video-only field: {marker}")

    sub_source = str(subtitle.get("source", "") or "")
    if sub_source == "opencli-auto" or "OpenCLI" in str(subtitle.get("lan", "")):
        if "官方字幕" in content and "自动字幕" not in content and "非官方" not in content:
            errors.append("OpenCLI auto-subtitle is presented as official subtitle")
    elif subtitle.get("available") is False:
        if re.search(r"字幕来源[：:]\s*官方字幕", content):
            errors.append("unavailable subtitle is presented as official subtitle")
    return errors


def _validate_final_markdown(content: str, data: dict | None = None) -> None:
    """Reject empty, unfinished, structurally broken, or source-mismatched Markdown."""
    if not isinstance(content, str) or not content.strip():
        raise ValueError("Markdown is empty.")
    errors = []
    found = [marker for marker in _STRUCTURED_DRAFT_MARKERS if marker in content]
    if found:
        errors.append(
            "unfinished structured draft "
            f"({', '.join(found)}); provide finalized Markdown via --ima-raw-md"
        )
    errors.extend(_markdown_table_errors(content))
    errors.extend(_empty_section_errors(content))
    errors.extend(_source_claim_errors(content, data))
    if errors:
        raise ValueError("Final Markdown validation failed: " + "; ".join(errors[:4]))


def _build_source_disclaimer(data: dict, lang: str = "zh") -> str:
    """Build a concise disclaimer that matches the actual source and extraction path."""
    source = data.get("source", "")
    subtitle = data.get("subtitle") or {}
    if not isinstance(subtitle, dict):
        subtitle = {}

    video_sources = {"bilibili", "youtube", "xiaohongshu", "douyin", "weishi"}
    subtitle_info = " ".join(
        str(subtitle.get(key, "")) for key in ("lan", "note", "source")
    )
    is_asr = (
        "ASR" in subtitle_info.upper()
        or "语音识别" in subtitle_info
        or "语音轉寫" in subtitle_info
        or bool(data.get("asr_backend"))
    )

    if lang == "en":
        if source == "github":
            return "Generated from repository metadata and README; this is not a full code, security, or maintenance audit. Verify important claims in the repository."
        if source == "webpage":
            return "Generated from the extractable page content; extraction may be incomplete or the page may change. Verify important details against the original."
        if source in video_sources and is_asr:
            return "Based on automatic speech recognition (ASR), which may misrecognize words or numbers; visual information may be missing."
        if source in video_sources and subtitle.get("available"):
            return "Based on the available subtitles; facts have not been independently verified and visual details may be missing."
        if source in video_sources:
            return "No usable subtitles or transcript were obtained. Any external material is not a verbatim account of the video."
        return "Automatically generated from the available source data; verify important details against the original."

    if source == "github":
        return "本文根据 GitHub 仓库资料与 README 自动整理，并非完整的代码、安全性或维护状况审查；重要信息请以仓库内容为准。"
    if source == "webpage" and data.get("rendered"):
        return "本文依据浏览器渲染取得的微信公众号原文正文整理；正文与排版可能随原文更新，重要信息请回原文核对。"
    if source == "webpage":
        return "本文根据可提取的网页正文整理；正文可能不完整或随页面更新，重要信息请回到原文核对。"
    if source in video_sources and is_asr:
        return "本文依据音轨 AI 语音识别（ASR）转写整理，可能有用字或数字误识，且未必涵盖画面信息。"
    if source in video_sources and subtitle.get("available"):
        return "本文依据可取得的字幕整理，未独立核实字幕中的事实，且可能未涵盖画面信息。"
    if source in video_sources:
        return "未取得可用字幕或转写；若有外部资料补充，并非视频原声逐字内容。"
    return "本文由可取得的来源资料自动整理；重要信息请对照原始内容核实。"


_JINJA_ENV = jinja2.Environment(
    loader=jinja2.FileSystemLoader(TEMPLATES_DIR),
    trim_blocks=True,
    lstrip_blocks=True,
    keep_trailing_newline=True,
)


def _render_template(source: str, context: dict) -> str:
    """按 source 选择模板渲染；lang=en 时优先用 <source>_en.md.j2，找不到则回退中文模板。"""
    lang = context.get('lang', 'zh')
    candidates = []
    if lang == 'en':
        candidates.append(f"{source}_en.md.j2")
    candidates.append(f"{source}.md.j2")
    for template_name in candidates:
        try:
            tpl = _JINJA_ENV.get_template(template_name)
            return tpl.render(**context)
        except jinja2.TemplateNotFound:
            continue
    # 通用 fallback：标题 + desc + 正文 + 参考资料
    lines = [f"# {context['title']}", "",
             f"> 来源：{source} · 链接：{context['url']}", ""]
    if context.get('desc'):
        lines += ["## 简介", "", context['desc'], ""]
    if context.get('content_markdown'):
        lines += ["## 内容", "", context['content_markdown'], ""]
    if not context.get('concise'):
        lines += ["## 参考资料", "", f"- 原始链接：{context['url']}", ""]
    lines += ["---", "",
              f"*本文档由 url-extract v{context['version']} 自动生成。*"]
    return "\n".join(lines)


def _build_markdown_content(data: dict, concise: bool = False) -> str:
    """
    将抽取结果组装成完整的结构化 Markdown 文档（v2.5.2：模板拆分为 templates/*.md.j2）。

    - bilibili / github / webpage / weishi → 各自模板
    - 未知 source → 通用 fallback
    - v2.7：concise=True（或 data['concise'] 为真）→ 精简模式，
      只保留内容主体与末尾的「重要声明」，省略其余章节。
    """
    ctx = _build_context_for_source(data)
    if concise:
        ctx['concise'] = True
    # v2.9.0：精煉結構化模式（--refined）——取代「精簡=只裁剪+整塊轉寫」的預設行為
    if ctx.get('refined'):
        _st = _load_structured()
        if _st is not None:
            _sk = _st.build_skeleton(data, brief=(data.get('sections_mode', 'brief') == 'brief'))
            if _sk.get('domain') and _sk.get('domain') != 'generic':
                data['structured'] = {
                    'domain': _sk['domain'],
                    'profile': _sk['profile'],
                    'sections': _sk['sections'],
                    'fields': _sk['fields'],
                    'transcript': _sk.get('transcript', ''),
                    'fallback': False,
                }
                return _st.render_structured_markdown(data, _sk)
            # 題材不在三類之内 → 回退到精簡模式（避免丟失正文），並記錄原因
            data['structured'] = {
                'domain': 'generic',
                'profile': _sk.get('profile', {}),
                'fallback': True,
                'fallback_reason': '題材未命中（運動 / 教學 / 科研），回退為精簡模式以保留正文',
            }
            ctx['concise'] = True
    return _render_template(ctx['source'], ctx)


def _sanitize_filename(title: str) -> str:
    """将标题转换为合法文件名。"""
    safe = re.sub(r'[^\w\u4e00-\u9fff\-]', '_', title)
    safe = re.sub(r'_+', '_', safe).strip('_')
    if len(safe) > 60:
        safe = safe[:60]
    return safe or 'extract'


def _upload_to_ima_raw(data: dict, source_url: str, external_md_path: str = ""):
    """将抽取结果作为 Markdown 文件上传到 IMA「RAW」个人知识库。

    v2.5 新增：若 external_md_path 指定了外部 Markdown 文件，优先上传该文件内容
    （用于 agent 生成的高质量精华文档），否则使用脚本自动生成的 Markdown。
    """
    ima = _get_ima_client()
    kb_name = "RAW"
    title = data.get("title", "") or data.get("full_name", "")

    # 查找 RAW 知识库
    print(f"[IMA] 正在查找知识库「{kb_name}」...", file=sys.stderr)
    kb = ima.find_kb_by_name(kb_name)
    if not kb:
        print(f"[IMA] 错误：未找到知识库「{kb_name}」。请确认 IMA 中已创建该知识库且有写入权限。", file=sys.stderr)
        return False

    kb_id = kb["id"]

    # 构建 Markdown 文件名和内容
    safe_title = _sanitize_filename(title)
    file_name = f"{safe_title}.md"

    # v2.5: 优先使用外部 Markdown 文件（agent 生成的高质量精华）
    if external_md_path and os.path.isfile(external_md_path):
        with open(external_md_path, "r", encoding="utf-8") as f:
            md_content = f.read()
        print(f"[IMA] 使用外部 Markdown 文件: {external_md_path} ({len(md_content)} chars)", file=sys.stderr)
    else:
        # v2.5.1: B站无字幕且无外部 MD 文件时，阻止上传空壳内容
        if data.get('source') == 'bilibili':
            subtitle = data.get('subtitle', {})
            if not subtitle.get('available'):
                print("[IMA] ⚠️ B站视频无字幕，Markdown 内容不完整，跳过上传。", file=sys.stderr)
                print("[IMA]    请先用 WebSearch + defuddle 补充内容，生成完整 Markdown 后通过 --ima-raw-md 上传。", file=sys.stderr)
                return False
        md_content = _build_markdown_content(data)

    try:
        _validate_final_markdown(md_content, data)
    except ValueError as e:
        print(f"[IMA] ⚠️ 拒绝上传未完成的 Markdown: {e}", file=sys.stderr)
        return False

    # 上传 Markdown 文件（check_repeated_names 在 upload_markdown_to_kb 内部执行）
    print(f"[IMA] 正在上传 Markdown 到知识库「{kb_name}」: {file_name}", file=sys.stderr)
    try:
        resp = ima.upload_markdown_to_kb(kb_id, file_name, md_content)
        if resp.get("skipped"):
            print(f"[IMA] ⏭️ 文件已存在，跳过: {file_name}", file=sys.stderr)
            return True
        if resp.get("code") == 0:
            print(f"[IMA] ✅ Markdown 已上传: {file_name}", file=sys.stderr)
            return True
        else:
            print(f"[IMA] ⚠️ 上传失败: {resp.get('msg', '未知错误')}，降级为 URL 导入", file=sys.stderr)
            resp = ima.import_url(kb_id, [source_url])
            if resp.get("code") == 0:
                print(f"[IMA] ✅ URL 已导入: {source_url}", file=sys.stderr)
                return True
            return False
    except Exception as e:
        print(f"[IMA] ⚠️ Markdown 上传失败: {e}，降级为 URL 导入", file=sys.stderr)
        try:
            resp = ima.import_url(kb_id, [source_url])
            if resp.get("code") == 0:
                print(f"[IMA] ✅ URL 已导入: {source_url}", file=sys.stderr)
                return True
        except Exception as e2:
            print(f"[IMA] ❌ URL 导入也失败: {e2}", file=sys.stderr)
        return False


def self_test() -> int:
    """来源健康探测：检查依赖工具与关键端点可达性。

    返回退出码：全部健康=0，有异常=1。不抽取任何内容。
    用途：当某平台改接口/反爬时，对应端点会变红，便于即时发现护城河损耗。
    """
    _configure_stdio_utf8()
    print("=== URL Extract 来源健康探测 (self-test) ===\n", file=sys.stderr)

    # 1. 依赖工具
    print("[1/2] 依赖工具检查:", file=sys.stderr)
    deps = {
        "yt-dlp": shutil.which("yt-dlp") or shutil.which("yt-dlp.exe"),
        "ffmpeg": shutil.which("ffmpeg"),
        "whisper": shutil.which("whisper") or shutil.which("whisper-cpp"),
        "defuddle": _get_defuddle_cmd()[0],
        "opencli": _get_opencli_cmd(),
        "node": shutil.which("node"),
        "npm": shutil.which("npm"),
    }
    try:
        from . import wechat as _wechat_mod
        deps["playwright"] = "ok" if _wechat_mod.browser_available() else "⚠️ 缺失"
        deps["chromium"] = _wechat_mod._chromium_executable() or "⚠️ 缺失"
    except Exception:
        deps["playwright"] = "⚠️ 缺失"
    for name, path in deps.items():
        status = "✅" if path else "⚠️ 缺失"
        print(f"      {name:<10} {status}", file=sys.stderr)

    # 2. 端点可达性（经 SSRF 防护的 safe_request 手动跟随跳转）
    print("\n[2/2] 来源端点检查:", file=sys.stderr)
    endpoints = {
        "bilibili":     "https://api.bilibili.com/x/web-interface/view?bvid=BV1GJ411x7h7",
        "github":       "https://api.github.com/",
        "youtube":      "https://www.youtube.com/oembed?url=https://youtu.be/dQw4w9WgXcQ&format=json",
        "xiaohongshu":  "https://www.xiaohongshu.com/",
        "douyin":       "https://www.douyin.com/",
        "webpage":      "https://example.com/",
        "wechat":       "https://mp.weixin.qq.com/",
    }
    any_fail = False
    for name, url in endpoints.items():
        try:
            r = safe_request("GET", url, timeout=10)
            code = getattr(r, "status_code", 0) if r is not None else None
            ok = code is not None and code < 400
            status = "✅" if ok else f"⚠️ HTTP {code}"
            if not ok:
                any_fail = True
        except Exception as e:
            status = f"❌ {type(e).__name__}"
            any_fail = True
        print(f"      {name:<12} {status}", file=sys.stderr)

    # 3. IMA 凭证
    ima_cfg = bool(os.environ.get("IMA_OPENAPI_CLIENTID") and os.environ.get("IMA_OPENAPI_APIKEY"))
    print(f"\n[IMA] 凭证配置: {'✅ 已配置' if ima_cfg else '⚠️ 未配置（--ima-raw / --upload-ima 将不可用）'}", file=sys.stderr)

    print("\n=== 探测完成 ===", file=sys.stderr)
    if any_fail:
        print("提示：带 ⚠️/❌ 的项目仍可运行，但相关来源可能降级或不可用。", file=sys.stderr)
        return 1
    print("全部来源健康。", file=sys.stderr)
    return 0


def _load_structured():
    """載入 structured 模組（v2.9.0 結構化輸出模式）。"""
    try:
        from . import structured as _mod
        return _mod
    except ImportError:
        pass
    try:
        import importlib.util
        _here = os.path.dirname(os.path.abspath(__file__))
        _spec = importlib.util.spec_from_file_location(
            '_url_extract_structured', os.path.join(_here, 'structured.py'))
        if _spec is None or _spec.loader is None:
            return None
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        return _mod
    except Exception:
        return None


def _load_promptdoc():
    """載入 promptdoc 模組（v2.16.0 提示詞文件）。"""
    try:
        from . import promptdoc as _mod
        return _mod
    except ImportError:
        pass
    try:
        import importlib.util
        _here = os.path.dirname(os.path.abspath(__file__))
        _spec = importlib.util.spec_from_file_location(
            '_url_extract_promptdoc', os.path.join(_here, 'promptdoc.py'))
        if _spec is None or _spec.loader is None:
            return None
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        return _mod
    except Exception:
        return None


def _prompt_source_text(data: dict) -> str:
    """收集可扫描提示詞的文本：字幕 / 轉寫 / 正文 / 描述。"""
    parts = []
    for key in ('transcript', 'content_markdown', 'desc', 'description', 'full_text'):
        v = data.get(key)
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    sub = data.get('subtitle') or {}
    if isinstance(sub, dict):
        v = sub.get('full_text')
        if isinstance(v, str) and v.strip():
            parts.append(v.strip())
    return '\n\n'.join(parts)


def _source_label_for(data: dict) -> str:
    src = data.get('source', '')
    labels = {
        'bilibili': 'B站视频', 'youtube': 'YouTube 视频', 'xiaohongshu': '小红书笔记',
        'douyin': '抖音视频', 'weishi': '腾讯微视视频', 'github': 'GitHub 仓库',
        'webpage': '网页文章',
    }
    if src == 'text':
        # 正文抽取失败、只有本地文字时的兜底：按域名猜来源
        host = urlparse(data.get('url', '') or '').netloc
        host_labels = {
            'www.bilibili.com': 'B站视频', 'bilibili.com': 'B站视频',
            'www.youtube.com': 'YouTube 视频', 'mp.weixin.qq.com': '微信公众号文章',
            'www.xiaohongshu.com': '小红书笔记',
        }
        base = host_labels.get(host, host or '原内容')
    else:
        base = labels.get(src, src or '原内容')
    title = data.get('title') or data.get('full_name') or ''
    if title:
        return '%s《%s》' % (base, title[:60])
    return base


def _default_prompt_doc_path(data: dict, out_hint: str = '') -> str:
    """提示詞文档默认输出路径：與 --output 同目錄，前綴 <來源>提示詞_<標題>.md"""
    src = data.get('source', 'webpage')
    prefix = _SOURCE_PREFIX.get(src, '提示词_').replace('精华_', '')
    title = _sanitize_filename(data.get('title') or data.get('full_name') or '提示词')
    base = os.path.dirname(os.path.abspath(out_hint)) if out_hint else os.getcwd()
    return os.path.join(base, '%s提示词_%s.md' % (prefix, title))


def _load_card_builder():
    """載入 card_builder 模組（相容套件內匯入與直接以檔案路徑載入兩種情況）。"""
    try:
        from . import card_builder as _mod
        return _mod
    except ImportError:
        pass
    try:
        import importlib.util
        _here = os.path.dirname(os.path.abspath(__file__))
        _spec = importlib.util.spec_from_file_location(
            '_url_extract_card_builder', os.path.join(_here, 'card_builder.py'))
        if _spec is None or _spec.loader is None:
            return None
        _mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_mod)
        return _mod
    except Exception:
        return None


def main():
    _configure_stdio_utf8()
    parser = argparse.ArgumentParser(description=f'通用内容精华抽取 v{__version__} (defuddle + IMA 集成)')
    parser.add_argument('link', nargs='?', help='链接（B站/GitHub/网页/微视）。使用 --self-test 时可省略')
    parser.add_argument('--output', '-o', default='extract_result.json', help='输出JSON路径')
    parser.add_argument('--upload-ima', action='store_true', help='抽取后导入 URL 到 IMA 知识库')
    parser.add_argument('--ima-kb', type=str, default='', help='目标 IMA 知识库名称（需配合 --upload-ima）')
    parser.add_argument('--ima-raw', action='store_true', help='上传最终 Markdown 到 IMA「RAW」；精炼模式必须同时提供 --ima-raw-md')
    parser.add_argument('--ima-raw-md', type=str, default='', help='指定已完成的最终 Markdown 文件；可供 IMA 与 --local-out 使用')
    parser.add_argument('--local-out', type=str, default='', help='将最终 Markdown 写入本地目录；精炼模式须同时提供 --ima-raw-md')
    parser.add_argument('--self-test', action='store_true', help='运行来源健康探测（依赖与端点可达性），不抽取任何内容')
    # B站 风控缓解参数（任一缺失则从对应环境变量读取，都缺失则不注入 Cookie）
    parser.add_argument('--sessdata', type=str, default=os.environ.get('BILIBILI_SESSDATA', ''), help='B站 SESSDATA Cookie，用于缓解风控（也可设环境变量 BILIBILI_SESSDATA）')
    parser.add_argument('--bili-jct', type=str, default=os.environ.get('BILIBILI_BILI_JCT', ''), help='B站 bili_jct Cookie（也可设环境变量 BILIBILI_BILI_JCT）')
    parser.add_argument('--dedeuserid', type=str, default=os.environ.get('BILIBILI_DEDEUSERID', ''), help='B站 DedeUserID Cookie（也可设环境变量 BILIBILI_DEDEUSERID）')
    parser.add_argument('--wbi-sign', choices=['on', 'off'], default='off', help='是否对 B站 API 请求加 wbi 签名（默认 off。开启会增加一次 nav 接口调用，但能提高 view/player/reply 接口在风控 IP 上的成功率）')
    parser.add_argument('--lang', choices=['zh', 'en'], default='zh', help='输出语言：zh=简体中文（默认）/ en=English（影响 Markdown 渲染与 IMA 上传文档）')
    parser.add_argument('--md', default='', help='输出 Markdown 到指定路径；精炼题材会生成待 Agent 补写的草稿（内容受 --lang 影响）')
    parser.add_argument('--concise', action='store_true', help='精简模式（旧版纯裁剪，兼容开关）：Markdown 只输出内容主体（字幕/正文/转写/README）+ 末尾「重要声明」，省略概览表、评论、参考资料等其余章节（同时作用于 --md / --local-out / --ima-raw）')
    parser.add_argument('--refined', action='store_true', help='精炼结构化草稿模式（默认）：脚本抽字段，Agent 根据骨架补写叙述；--md 输出草稿，--local-out / --ima-raw 仅接受已完成的 --ima-raw-md 文件')
    parser.add_argument('--full', action='store_true', help='完整模式（v2.10.0 新增）：保留概览表、评论、参考资料等全部章节，与 v2.9 之前的默认行为一致')
    parser.add_argument('--no-browser', action='store_true',
                        help='禁用公众号文章的浏览器渲染路径（默认启用，需要 playwright + chromium）')
    parser.add_argument('--sections', choices=['brief', 'full'], default='brief',
                        help='结构化章节粒度：brief=精简版 4–6 节（默认：先交精简版，要细节再说完整版）；full=完整 12 节结构')
    # 提示词文档（可选预设项）：从内容里抽提示词 → 另存一份「提示词生成提示词」文档
    parser.add_argument('--prompt-doc', nargs='?', const='auto', choices=['off', 'auto', 'ask'], default='off',
                        help='提示词文档（预设选项下的可选项）：auto=检测到提示词就自动生成；ask=生成并列出存疑条目交用户确认；off=关闭（默认）')
    parser.add_argument('--prompt-doc-out', default='', help='提示词文档输出路径（默认与 --output 同目录）')
    parser.add_argument('--prompt-doc-threshold', type=float, default=0.70,
                        help='提示词判定阈值：置信度低于此值进「待确认」清单（默认 0.70）')
    parser.add_argument('--prompt-doc-text', default='',
                        help='从本地文本文件抽取提示词（不扫抽取结果）——用于「画面/OCR 文字」这类不在正文里的提示词')
    parser.add_argument('--prompt-doc-title', default='',
                        help='提示词文档标题（默认取原内容标题；正文抽取失败时用它）')
    parser.add_argument('--prompt-doc-style', choices=['brief', 'full'], default='brief',
                        help='提示词文档形态：brief=人读版（每条一行，可直接复制，默认）；full=工程版（含原文、判定依据与完整待确认表）')
    parser.add_argument('--prompt-doc-variants', default='',
                        help='视觉方案清单文件（每行一个），渲染成「可以替换的视觉方案」小节')
    parser.add_argument('--prompt-doc-brief', default='',
                        help='人读版一行文案覆盖文件（JSON 数组：[{"title":..,"brief":..}]），按标题匹配')
    # 訓練卡（教學題材 + 有劑量 -> 可打印卡片）v2.8.0
    parser.add_argument('--card', nargs='?', const='ask', choices=['ask', 'auto', 'off'], default='off',
                        help='訓練卡功能：ask=判定為「教學題材+有劑量」時提示詢問使用者；auto=直接生成；off=關閉（預設）')
    parser.add_argument('--card-video', type=str, default='', help='訓練卡抽幀用本地影片路徑（配合 --card auto）')
    parser.add_argument('--card-content', type=str, default='', help='訓練卡內容 JSON（動作/劑量/要點，配合 --card auto）')
    parser.add_argument('--card-out', type=str, default='', help='訓練卡輸出目錄（預設與 --output 同目錄）')
    parser.add_argument('--card-keywords', type=str, default='', help='訓練卡去浮水印關鍵字，逗號分隔（如 GYMZONE,bilibili）')
    parser.add_argument('--card-style', type=str.upper, default='B', choices=['A', 'B', 'C', 'D'],
                        help='訓練卡版式：A=雜誌編輯 / B=教練板（預設）/ C=訓練手帳 / D=瑞士極簡')
    args = parser.parse_args()

    # 健康探测模式：不抽取内容，仅检查依赖与端点
    if args.self_test:
        sys.exit(self_test())

    # 非探测模式必须提供链接
    if not args.link:
        parser.error("需要提供链接，或使用 --self-test 进行健康探测")

    # 注入 B站 Cookie + wbi 开关（如果提供了 SESSDATA 或 wbi-sign on）
    if args.sessdata:
        set_bili_cookies(sessdata=args.sessdata, bili_jct=args.bili_jct or None, dedeuserid=args.dedeuserid or None)
    if args.wbi_sign == 'on':
        set_wbi_enabled(True)

    # 1) 验证 URL（防 SSRF）
    # 2) 捕获 URLError（URL 解析失败）和其它异常
    try:
        validate_url(args.link)
    except URLError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    try:
        data = extract(args.link)
    except URLError as e:
        if args.prompt_doc != 'off' and args.prompt_doc_text:
            # 提示詞只存在於「畫面/OCR 文字」時（如螢幕錄製視頻），正文抽取失敗不該擋住提示詞文件
            print(f"WARN: 正文抽取失敗（{e}），但指定了 --prompt-doc-text，繼續生成提示詞文件", file=sys.stderr)
            data = {'source': 'text', 'title': '', 'url': args.link, 'error': str(e)}
        else:
            print(f"ERROR: {e}", file=sys.stderr)
            sys.exit(1)
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as e:
        # 其它未捕获异常：打印堆栈 + 退出码 1
        import traceback
        if args.prompt_doc != 'off' and args.prompt_doc_text:
            print(f"WARN: 正文抽取失敗（{type(e).__name__}: {e}），但指定了 --prompt-doc-text，繼續生成提示詞文件", file=sys.stderr)
            data = {'source': 'text', 'title': '', 'url': args.link, 'error': str(e)}
        else:
            print(f"ERROR: 抽取失败 ({type(e).__name__}): {e}", file=sys.stderr)
            traceback.print_exc(file=sys.stderr)
            sys.exit(1)
    global _WECHAT_BROWSER_ENABLED
    if args.no_browser:
        _WECHAT_BROWSER_ENABLED = False
    data['extracted_at'] = datetime.now(tz=CST).strftime('%Y-%m-%d %H:%M:%S')
    data['version'] = __version__
    data['lang'] = args.lang
    # v2.10.0：默认输出改为「精炼结构化」；--full 回退完整版，--concise 保留旧纯裁剪
    if args.concise:
        mode = 'concise'
    elif args.full:
        mode = 'full'
    else:
        mode = 'refined'
    data['concise'] = (mode == 'concise')
    data['refined'] = (mode == 'refined')
    data['sections_mode'] = args.sections if mode == 'refined' else 'full'
    data['markdown_mode'] = mode
    data['markdown_status'] = 'ready'

    # ---- 結構化骨架（v2.9.0）：腳本先抽可判定字段，敘述部分交給模型 ----
    if mode == 'refined':
        _st = _load_structured()
        if _st is None:
            print("[STRUCTURED] 警告: 無法載入 structured 模組，回退為精簡模式", file=sys.stderr)
            data['refined'] = False
            data['markdown_mode'] = 'concise'
        else:
            _sk = _st.build_skeleton(data, brief=(data.get('sections_mode', 'brief') == 'brief'))
            data['structured'] = {
                'domain': _sk['domain'],
                'profile': _sk['profile'],
                'sections': _sk['sections'],
                'fields': _sk['fields'],
                'transcript': _sk.get('transcript', ''),
                'fallback': _sk['domain'] == 'generic',
                'prompt_candidates': _sk.get('fields', {}).get('prompts', []),
            }
            if _sk['domain'] == 'generic':
                print("[STRUCTURED] 題材未命中（評測 / 運動 / 教學 / 科研），回退為精簡模式以保留正文", file=sys.stderr)
            else:
                data['markdown_status'] = 'draft'
                _f = _sk['fields']
                print(f"[STRUCTURED] 題材判定：{_sk['profile'].get('label', _sk['domain'])}"
                      f"（confidence={_sk['profile'].get('confidence')}）"
                      f"｜動作 {len(_f['actions'])} / 劑量 {len(_f['doses'])} / 週計劃 {len(_f['weekly_plan'])}"
                      f" / 閾值 {len(_f['levels'])} / FAQ {len(_f['faq'])} / 安全 {len(_f['safety'])}"
                      f" / 文獻 {len(_f['refs'])}"
                      f" / 提示詞 {len(_f.get('prompts', []))}", file=sys.stderr)

    # ---- 提示詞文件（可選預設項，v2.16.0）----
    if args.prompt_doc != 'off':
        _pd = _load_promptdoc()
        if _pd is None:
            print("[PROMPT] 警告: 無法載入 promptdoc 模組，跳過提示詞文件", file=sys.stderr)
        else:
            _text = _prompt_source_text(data)
            _text_from = '正文 / 字幕文本扫描（规则判定）'
            if args.prompt_doc_text:
                try:
                    with open(args.prompt_doc_text, encoding='utf-8') as _tf:
                        _text = _tf.read()
                    _text_from = '本地文本文件 %s（规则判定）' % os.path.basename(args.prompt_doc_text)
                except OSError as _e:
                    print('[PROMPT] 讀取 %s 失敗: %s' % (args.prompt_doc_text, _e), file=sys.stderr)
            _cands = _pd.detect_prompt_candidates(_text)
            _conf, _pend = _pd.split_by_confidence(_cands, threshold=args.prompt_doc_threshold)
            if _cands:
                _meta = {
                    'title': (args.prompt_doc_title or data.get('title') or data.get('full_name')
                              or (os.path.splitext(os.path.basename(args.prompt_doc_text))[0] if args.prompt_doc_text else '')
                              or '提示詞集'),
                    'url': data.get('url', '') or source_url,
                    'source_label': _source_label_for(data),
                    'extract_method': _text_from,
                    'threshold': args.prompt_doc_threshold,
                    'extracted_at': data.get('extracted_at', ''),
                    'version': __version__,
                }
                # 视觉方案清单 / 人读版一行文案覆盖
                if args.prompt_doc_variants:
                    try:
                        with open(args.prompt_doc_variants, encoding='utf-8') as _vf:
                            _meta['variants'] = [l.strip() for l in _vf if l.strip()]
                    except OSError as _e:
                        print('[PROMPT] 讀取視覺方案失敗: %s' % _e, file=sys.stderr)
                if args.prompt_doc_brief:
                    try:
                        import json as _json
                        with open(args.prompt_doc_brief, encoding='utf-8') as _bf:
                            _ov = _json.load(_bf)
                        _map = {str(x.get('title', '')).strip(): x.get('brief', '') for x in (_ov or []) if isinstance(x, dict)}
                        for _c in _conf:
                            _t = (_c.get('title') or '').strip()
                            if _t in _map and _map[_t]:
                                _c['brief'] = _map[_t]
                    except Exception as _e:
                        print('[PROMPT] 讀取一行文案覆蓋失敗: %s' % _e, file=sys.stderr)
                if args.prompt_doc_style == 'brief':
                    try:
                        from . import promptdoc_brief as _pdb
                        _doc = _pdb.render_prompt_doc_brief(_meta, _conf, _pend, lang=args.lang)
                    except Exception as _e:
                        print('[PROMPT] 人讀版渲染失敗，回退工程版: %s' % _e, file=sys.stderr)
                        _doc = _pd.render_prompt_doc(_meta, _conf, _pend, lang=args.lang)
                else:
                    _doc = _pd.render_prompt_doc(_meta, _conf, _pend, lang=args.lang)
                _out = args.prompt_doc_out or _default_prompt_doc_path(data, args.output)
                try:
                    os.makedirs(os.path.dirname(os.path.abspath(_out)) or '.', exist_ok=True)
                    with open(_out, 'w', encoding='utf-8') as _f:
                        _f.write(_doc)
                except OSError as _e:
                    print("[PROMPT] 寫入失敗: %s" % _e, file=sys.stderr)
                    _out = ''
                data['prompt_doc'] = {
                    'enabled': True,
                    'mode': args.prompt_doc,
                    'path': _out,
                    'confirmed': len(_conf),
                    'pending': len(_pend),
                    'candidates': _cands[:40],
                    'pending_items': [
                        {'text': c.get('text', ''), 'kind': c.get('kind', ''),
                         'confidence': c.get('confidence', 0), 'evidence': c.get('evidence', '')}
                        for c in _pend
                    ],
                    'confirmed_items': [
                        {'text': c.get('text', ''), 'kind': c.get('kind', ''),
                         'confidence': c.get('confidence', 0), 'evidence': c.get('evidence', '')}
                        for c in _conf
                    ],
                }
                print("[PROMPT] 檢測到 %d 條候選（已確認 %d，待確認 %d）→ %s"
                      % (len(_cands), len(_conf), len(_pend), _out), file=sys.stderr)
                if _pend and args.prompt_doc == 'ask':
                    print("[PROMPT][待確認] 以下條目不確定是否算提示詞，需在使用者確認後才並入清單：", file=sys.stderr)
                    for _i, _c in enumerate(_pend[:10], 1):
                        print("  %02d [%.2f] %s" % (_i, float(_c.get('confidence', 0)),
                                                  _c.get('text', '').replace('\n', ' ')[:70]), file=sys.stderr)
            else:
                data['prompt_doc'] = {'enabled': True, 'mode': args.prompt_doc,
                                      'path': '', 'confirmed': 0, 'pending': 0,
                                      'candidates': [], 'pending_items': [], 'confirmed_items': []}
                print("[PROMPT] 未檢測到提示詞候選", file=sys.stderr)

    # ---- 訓練卡判定（v2.8.0）----
    if args.card != 'off':
        _cb = _load_card_builder()
        if _cb is None:
            print("[CARD] 警告: 無法載入 card_builder，跳過訓練卡判定", file=sys.stderr)
        else:
            _text = (data.get('subtitle') or {}).get('full_text') or data.get('transcript') or ''
            _text = _text or data.get('content_markdown', '') or ''
            _cand = _cb.detect_card_candidate(_text)
            data['card'] = {
                'mode': args.card,
                'style': args.card_style.lower(),
                'eligible': _cand['eligible'],
                'dose_hits': _cand['dose_hits'],
                'marker_hits': _cand['marker_hits'],
                'evidence': _cand['evidence'],
                'doses': _cand['doses'],
                'personal_use_notice': _cb.PERSONAL_USE_NOTICE,
            }
            if _cand['eligible']:
                print("\n[CARD] 判定為「教學題材 + 有劑量」，建議詢問使用者是否生成訓練卡。", file=sys.stderr)
                for _e in _cand['evidence']:
                    print(f"       - {_e}", file=sys.stderr)
            else:
                print(f"\n[CARD] 未判定為教學題材（劑量命中 {_cand['dose_hits']} / 教學詞命中 {_cand['marker_hits']}），不生成訓練卡。", file=sys.stderr)
            if args.card == 'auto' and _cand['eligible']:
                if not args.card_video:
                    print("[CARD] --card auto 需要提供 --card-video；已跳過生成。", file=sys.stderr)
                else:
                    try:
                        if args.card_content:
                            with open(args.card_content, encoding='utf-8') as _f:
                                _content = json.load(_f)
                            _content_source = 'manual'
                        else:
                            from .card_content import build_card_content
                            _content = build_card_content(data)
                            _content_source = 'auto'
                        if not _content.get('exercises'):
                            print("[CARD] 自動組卡沒有找到動作；請提供 --card-content 或確認字幕包含動作。", file=sys.stderr)
                        else:
                            _out = args.card_out or (os.path.dirname(os.path.abspath(args.output)) or '.')
                            _kw = [k.strip() for k in args.card_keywords.split(',') if k.strip()]
                            _res = _cb.build_card(args.card_video, _content, _out,
                                                  source_url=data.get('url', args.link), keywords=_kw,
                                                  card_style=args.card_style, lang=args.lang)
                            _res['content_source'] = _content_source
                            data['card']['result'] = _res
                            print(f"[CARD] 訓練卡已生成（{_res.get('card_style_label', args.card_style)}，內容來源：{_content_source}）: {_res['pdf']}", file=sys.stderr)
                    except Exception as e:
                        print(f"[CARD] 生成失敗: {type(e).__name__}: {e}", file=sys.stderr)

    with open(args.output, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)

    print(f"\n✅ 抽取完成 -> {args.output}", file=sys.stderr)
    print(f"   来源: {data.get('source')}", file=sys.stderr)
    print(f"   标题: {data.get('title', data.get('full_name', 'N/A'))}", file=sys.stderr)
    engine = data.get('note', '')
    if 'defuddle' in engine:
        print(f"   引擎: defuddle CLI (本地提取)", file=sys.stderr)

    # 额外输出 Markdown（受 --lang 影响）
    if args.md:
        md = _build_markdown_content(data)
        with open(args.md, 'w', encoding='utf-8') as f:
            f.write(md)
        if data.get('markdown_status') == 'draft':
            print(f"\n⚠️ Markdown 草稿已写出 -> {args.md}（補完 TODO／原文錨點後，請用 --ima-raw-md 指定最終文件）", file=sys.stderr)
        else:
            print(f"\n✅ Markdown 已写出 -> {args.md}", file=sys.stderr)

    # 知识库写入（多 sink，任一成功即 ok；全失败才 exit 1，避免单点故障）
    sinks = _build_sinks(args)
    if sinks:
        source_url = data.get('url', args.link)
        ok = _run_sinks(sinks, data, source_url, args.ima_raw_md)
        if not ok:
            print("[upload] ❌ 所有知识库写入目标均失败，退出码 1。", file=sys.stderr)
            sys.exit(1)

if __name__ == '__main__':
    main()
