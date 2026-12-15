"""小红书 SPA 页面状态抽取（免登录）。

2026-12 实测发现：小红书 discovery 页面（带 xsec_token 的分享链接）虽然只是 SPA 外壳，
但 `__INITIAL_STATE__` 里仍带完整 noteData —— 标题、作者、互动数、封面、video stream
（含 h264/h265 master_url）以及**字幕轨 URL**（sns-subtitle-s2.xhscdn.com/*.srt）。

因此无需登录态即可拿到：
  - 笔记元数据（标题 / 描述 / 话题 / 作者 / 点赞收藏评论分享）
  - 视频 CDN 直链（h264 / h265）
  - 平台中文字幕轨（zh-CN）→ 可直接当转写用，省掉 ASR

本模块只放纯函数（不联网），方便单测；联网部分在 extract.py 里。
"""

import json
import re

_STATE_MARKER = '__INITIAL_STATE__'
_SRT_TIME_RE = re.compile(
    r'(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})\s*-->\s*(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})'
)


def parse_initial_state(html: str) -> dict:
    """从小红书页面 HTML 里解析 __INITIAL_STATE__ → noteData 字典。

    解析失败返回 {}（不抛异常）。
    """
    if not html:
        return {}
    idx = html.find(_STATE_MARKER)
    if idx < 0:
        return {}
    start = html.find('=', idx)
    if start < 0:
        return {}
    start += 1
    end = html.find('</script>', start)
    if end < 0:
        return {}
    raw = html[start:end].strip().rstrip(';')
    if not raw:
        return {}
    data = None
    for candidate in (raw, raw.replace('undefined', 'null')):
        try:
            data = json.loads(candidate)
            break
        except Exception:
            continue
    if not isinstance(data, dict):
        return {}
    note_data = data.get('noteData')
    if not isinstance(note_data, dict):
        return {}
    inner = note_data.get('data')
    if not isinstance(inner, dict):
        return {}
    note = inner.get('noteData')
    return note if isinstance(note, dict) else {}


def _as_dict(value):
    """兼容 media / mediaV2 可能是 dict 或 JSON 字符串两种形态。"""
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value.strip().startswith('{'):
        try:
            parsed = json.loads(value)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


def note_identity(note: dict) -> dict:
    """从 noteData 里抽出最小身份信息。"""
    note = note or {}
    user = note.get('user') or {}
    illegal = note.get('illegalInfo') or {}
    return {
        'note_id': note.get('noteId', '') or '',
        'title': note.get('title', '') or '',
        'desc': note.get('desc', '') or '',
        'author': user.get('nickName', '') or '',
        'author_uid': user.get('userId', '') or '',
        'author_avatar': user.get('avatar', '') or '',
        'illegal_info': illegal.get('desc', '') or '',
        'type': note.get('type', '') or '',
        'publish_ts_ms': int(note.get('time', 0) or 0),
        'update_ts_ms': int(note.get('lastUpdateTime', 0) or 0),
    }


def note_images(note: dict) -> list:
    """封面/图片列表（每项含 url）。"""
    out = []
    for item in (note or {}).get('imageList') or []:
        if not isinstance(item, dict):
            continue
        url = item.get('url', '') or ''
        if url:
            out.append({'url': url, 'width': item.get('width', 0), 'height': item.get('height', 0)})
    return out


def note_interactions(note: dict) -> dict:
    """互动数据（点赞 / 收藏 / 评论 / 分享）。"""
    info = (note or {}).get('interactInfo') or {}
    return {
        'liked_count': info.get('likedCount', '') or '',
        'collected_count': info.get('collectedCount', '') or '',
        'comment_count': info.get('commentCount', '') or '',
        'share_count': info.get('shareCount', '') or '',
    }


def video_streams(note: dict) -> dict:
    """视频 CDN 直链（h264 / h265）+ 封面 + 时长。

    小红书同时在 media.stream 与 mediaV2.stream 里放流表，两处都读一遍兜底。
    """
    video = (note or {}).get('video') or {}
    media = _as_dict(video.get('media'))
    media_v2 = _as_dict(video.get('mediaV2'))
    sources = []
    for blob in (media, media_v2):
        stream = blob.get('stream') if isinstance(blob, dict) else None
        if isinstance(stream, dict):
            sources.append(stream)

    out = {'h264_url': '', 'h265_url': '', 'cover_url': '', 'duration_sec': 0, 'width': 0, 'height': 0}
    for stream in sources:
        for codec in ('h264', 'h265'):
            arr = stream.get(codec) or []
            if not arr or not isinstance(arr[0], dict):
                continue
            first = arr[0]
            url = first.get('master_url') or first.get('masterUrl') or ''
            if not url:
                backups = first.get('backup_urls') or first.get('backupUrls') or []
                url = backups[0] if backups else ''
            if url and not out.get(f'{codec}_url'):
                out[f'{codec}_url'] = url
            if not out['width']:
                out['width'] = int(first.get('width', 0) or 0)
                out['height'] = int(first.get('height', 0) or 0)
            if not out['duration_sec']:
                dur = first.get('duration', 0) or 0
                out['duration_sec'] = int(round(float(dur) / 1000)) if float(dur or 0) > 1000 else int(dur or 0)

    vinfo = media.get('video') or media_v2.get('video') or {}
    if not out['duration_sec']:
        out['duration_sec'] = int(vinfo.get('duration', 0) or 0)
    if not out['width']:
        out['width'] = int(vinfo.get('width', 0) or 0)
        out['height'] = int(vinfo.get('height', 0) or 0)

    image = media.get('image') or media_v2.get('image') or {}
    if isinstance(image, dict):
        out['cover_url'] = image.get('first_frame', '') or out['cover_url']
    if not out['cover_url']:
        images = note_images(note)
        if images:
            out['cover_url'] = images[0]['url']
    return out


def subtitle_tracks(note: dict) -> list:
    """字幕轨列表，按优先级 zh-CN → source → en-US。

    每项：{'lang': 'zh-CN', 'url': 'https://sns-subtitle-s2.xhscdn.com/....srt', 'type': 0|1}
    """
    video = (note or {}).get('video') or {}
    media_v2 = _as_dict(video.get('mediaV2'))
    subs = _as_dict(_as_dict(media_v2.get('video')).get('subtitles'))
    if not isinstance(subs, dict):
        return []
    tracks = []
    for key in ('zh-CN', 'source', 'en-US'):
        for item in subs.get(key) or []:
            if not isinstance(item, dict):
                continue
            url = item.get('url', '') or ''
            if not url:
                continue
            tracks.append({
                'lang': item.get('language', key) or key,
                'url': url,
                'type': item.get('type', 0),
                'group': key,
            })
    return tracks


def parse_srt(text: str) -> tuple:
    """解析 SRT 字幕 → (全文, 分段列表)。

    分段元素：{'timestamp': float, 'substring': str}
    """
    segments = []
    lines = (text or '').replace('\r\n', '\n').split('\n')
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        if '-->' not in line:
            i += 1
            continue
        m = _SRT_TIME_RE.search(line)
        if not m:
            i += 1
            continue
        start = (
            int(m.group(1)) * 3600
            + int(m.group(2)) * 60
            + int(m.group(3))
            + int(m.group(4)) / 1000.0
        )
        i += 1
        buf = []
        while i < n and lines[i].strip():
            buf.append(lines[i].strip())
            i += 1
        body = ' '.join(buf).strip()
        if body:
            segments.append({'timestamp': float(start), 'substring': body})
    full = ' '.join(seg['substring'] for seg in segments).strip()
    return full, segments
