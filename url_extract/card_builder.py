#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
card_builder.py — 教学题材精华 → 可打印训练卡（Teaching Card Builder）

url-extract v2.7.0 配套模块。

能力：
1. detect_card_candidate()   判断文本是否属于「教学题材 + 有剂量」→ 是否询问用户生成训练卡
2. remove_watermarks_batch()  去除画面水印（角标 logo / 斜向文字水印 / 模板 / 手动矩形）
3. build_card()               组装 HTML → 渲染 A4 单页 PDF（附「私人使用，不可商用」声明）

命令行：
    python3 card_builder.py --video V.mp4 --transcript T.json --out DIR \
        --title "标题" --source-url "https://..." --frames 96,270,328

约束：
- 训练卡仅供个人学习使用，禁止商用（PERSONAL_USE_NOTICE 统一注入页尾）
- 去水印只处理平台/频道叠加层；页尾仍保留原视频出处与版权归属
"""
import argparse
import difflib
import glob
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

CARD_VERSION = '1.1.0'

# ------------------------------------------------------------------
# 声明文案
# ------------------------------------------------------------------
PERSONAL_USE_NOTICE = (
    "本训练卡仅供个人学习与私人参考使用，不得用于任何商业用途（不可商用）、"
    "不得转载、不得作为商业培训或产品素材。"
)
COPYRIGHT_NOTICE = (
    "图中画面版权归原作者及原发布平台所有；本卡片为个人学习用途的衍生整理，完整出处见页尾。"
)
PERSONAL_USE_NOTICE_EN = (
    "This training card is for personal study and private reference only. "
    "Do not use it commercially, repost it, or use it as training or product material."
)
COPYRIGHT_NOTICE_EN = (
    "The copyright of the video frames belongs to the original creator and platform. "
    "This card is a derivative summary for personal study; see the footer for the full source."
)
CARD_DISCLAIMER = (
    "剂量与研究数字均为视频转述，未独立核验原始文献；正式使用或引用前请对照原视频与原始文献核实。本工具请勿用于生产环境。"
)
CARD_DISCLAIMER_EN = (
    "Doses and research figures are as stated in the video and were not independently verified. "
    "Check the original video and papers before formal use or citation. This tool is not intended for production use."
)

# 四套版式：A 雜誌 / B 教練板（預設）/ C 手帳 / D 瑞士極簡
CARD_STYLES = {
    'A': 'editorial',
    'B': 'coach',
    'C': 'notebook',
    'D': 'swiss',
    'EDITORIAL': 'editorial',
    'COACH': 'coach',
    'NOTEBOOK': 'notebook',
    'SWISS': 'swiss',
}
CARD_STYLE_DEFAULT = 'B'
CARD_STYLE_LABELS = {
    'editorial': 'A · 雜誌編輯',
    'coach': 'B · 教練板',
    'notebook': 'C · 訓練手帳',
    'swiss': 'D · 瑞士極簡',
}


def normalize_card_style(style: str = CARD_STYLE_DEFAULT) -> str:
    """Accept A/B/C/D (or full names) and return the template suffix."""
    key = str(style or CARD_STYLE_DEFAULT).strip()
    normalized = CARD_STYLES.get(key.upper()) or CARD_STYLES.get(key.lower())
    return normalized or CARD_STYLES[CARD_STYLE_DEFAULT]

# ------------------------------------------------------------------
# 题材检测：教学 + 剂量
# ------------------------------------------------------------------
DOSAGE_PATTERNS = [
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*[-–—~～到至]\s*(?:\d+|[一二两三四五六七八九十]+)\s*秒', '时长区间'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*[×xX*]\s*(?:\d+|[一二两三四五六七八九十]+)\s*组', '组数×组'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*[-–—~～到至]\s*(?:\d+|[一二两三四五六七八九十]+)\s*次', '次数区间'),
    (r'每(?:天|周)\s*(?:\d+|[一二两三四五六七八九十]+)\s*次', '训练频率'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*秒', '秒数'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*次', '次数'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*组', '组数'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*分钟', '分钟'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*周', '周期'),
    (r'(?:\d+|[一二两三四五六七八九十]+)\s*[-–—~～到至]\s*(?:\d+|[一二两三四五六七八九十]+)\s*组', '组数区间'),
]
TEACHING_MARKERS = [
    '动作', '姿势', '要领', '示范', '教学', '练习', '训练', '步骤', '技巧',
    '教练', '保持', '发力', '呼吸', '热身', '拉伸', '康复', '组间', '进阶',
    '正确做法', '注意', '要点',
]
NEGATIVE_MARKERS = [
    '新闻', '发布会', '财报', '赛事结果', '小说', '音乐', 'MV', '直播回放',
    '广告', '优惠', '折扣', '开箱', 'vlog', 'VLOG',
]

CORNERS = {
    'TR': (0.70, 0.00, 0.30, 0.14),
    'TL': (0.00, 0.00, 0.30, 0.14),
    'BR': (0.70, 0.86, 0.30, 0.14),
    'BL': (0.00, 0.86, 0.30, 0.14),
}


def extract_dose_mentions(text: str, limit: int = 24) -> list:
    """抽取剂量片段（xx秒 × x组 / 每周x次 …）。"""
    if not text:
        return []
    found, seen = [], set()
    for pat, kind in DOSAGE_PATTERNS:
        for m in re.finditer(pat, text):
            key = m.group(0).strip()
            if key in seen:
                continue
            seen.add(key)
            found.append({
                'dose': key,
                'kind': kind,
                'context': text[max(0, m.start() - 14):m.end() + 14].replace('\n', ' ').strip(),
            })
            if len(found) >= limit:
                return found
    return found


def detect_card_candidate(text: str, min_dose: int = 3, min_marker: int = 3) -> dict:
    """
    判断文本是否属于「教学题材 + 有剂量」→ 应询问用户是否生成训练卡。
    """
    text = text or ''
    doses = extract_dose_mentions(text)
    dose_hits = len({d['dose'] for d in doses})
    markers = [m for m in TEACHING_MARKERS if m in text]
    negative = [n for n in NEGATIVE_MARKERS if n in text]
    eligible = dose_hits >= min_dose and len(markers) >= min_marker and not negative
    evidence = []
    if doses:
        evidence.append('剂量片段：' + '、'.join(sorted({d['dose'] for d in doses})[:6]))
    if markers:
        evidence.append('教学特征词：' + '、'.join(markers[:6]))
    if negative:
        evidence.append('非教学信号：' + '、'.join(negative[:3]))
    return {
        'eligible': eligible,
        'dose_hits': dose_hits,
        'marker_hits': len(markers),
        'negative_hits': negative,
        'doses': doses,
        'evidence': evidence,
    }


# ------------------------------------------------------------------
# 水印检测与去除
# ------------------------------------------------------------------
def _have_cv2():
    try:
        import cv2  # noqa
        return True
    except Exception:
        return False


def _ocr_tsv(img_path: str, lang: str = 'eng', psm: int = 11, conf_min: float = 20.0) -> list:
    """跑 tesseract TSV，返回 [(text, x, y, w, h, conf)]。"""
    if not shutil.which('tesseract'):
        return []
    try:
        r = subprocess.run(
            ['tesseract', img_path, 'stdout', '-l', lang, '--psm', str(psm), 'tsv'],
            capture_output=True, text=True, timeout=120)
    except Exception:
        return []
    out = []
    for line in r.stdout.split('\n')[1:]:
        p = line.split('\t')
        if len(p) < 12:
            continue
        txt = p[11].strip()
        if not txt:
            continue
        try:
            conf = float(p[10])
        except ValueError:
            continue
        if conf < conf_min:
            continue
        out.append((txt, int(p[6]), int(p[7]), int(p[8]), int(p[9]), round(conf, 1)))
    return out


def _match_keyword(text: str, keywords, ratio: float = 0.62) -> bool:
    """关键字匹配：先子串，再模糊（容忍 OCR 误读，如 GYMLONE vs GYMZONE）。"""
    up = text.upper()
    for k in keywords:
        kk = str(k).upper()
        if not kk:
            continue
        if kk in up:
            return True
        if len(kk) >= 4 and difflib.SequenceMatcher(None, up, kk).ratio() >= ratio:
            return True
    return False


def _stroke_mask(region):
    """区域内「小而高对比」的笔画掩码（平台角标 logo 的典型特征）。

    同时覆盖亮字与暗字：台标常是白字、黑字或半透明底上的对比文字，
    只看「比局部中位数更亮」会漏掉白底黑字。
    """
    import cv2
    import numpy as np
    if region.size == 0:
        return None
    g = cv2.cvtColor(region, cv2.COLOR_BGR2GRAY)
    med = cv2.medianBlur(g, 9)
    resp = g.astype(np.int16) - med.astype(np.int16)
    m = (np.abs(resp) > 30).astype(np.uint8)
    return cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))


def detect_static_corner_logos(frames, iou_thr: float = 0.25, min_px: int = 120):
    """
    跨帧一致性检测角标 logo：同一角落的叠加水印在所有帧位置一致，
    而场景内容每帧都不同。用平均成对 IoU 区分。

    返回 [(corner_name, (cx, cy, cw, ch))]，坐标为 0-1 相对值。
    """
    import numpy as np
    if len(frames) < 2:
        return []
    h, w = frames[0].shape[:2]
    found = []
    for label, (cx, cy, cw, ch) in CORNERS.items():
        masks = []
        for img in frames:
            reg = img[int(cy * h):int((cy + ch) * h), int(cx * w):int((cx + cw) * w)]
            m = _stroke_mask(reg)
            if m is None:
                return []
            masks.append(m)
        counts = [int(m.sum()) for m in masks]
        if min(counts) < min_px:
            continue
        ious = []
        for i in range(len(masks)):
            for j in range(i + 1, len(masks)):
                a, b = masks[i], masks[j]
                inter = np.logical_and(a, b).sum()
                union = np.logical_or(a, b).sum()
                ious.append(inter / union if union else 0.0)
        mean_iou = float(np.mean(ious)) if ious else 0.0
        if mean_iou >= iou_thr:
            found.append((label, (cx, cy, cw, ch), round(mean_iou, 3)))
    return found


def _rotated_ocr_hits(bgr, keywords, angles, upscale: int = 2):
    """旋转扫描 OCR：把画面旋转让斜向水印变成水平文字再识别，命中后反变换回原图坐标。"""
    import cv2
    import numpy as np
    h, w = bgr.shape[:2]
    hits = []
    for ang in angles:
        M = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), ang, 1.0)
        rot = cv2.warpAffine(bgr, M, (w, h), flags=cv2.INTER_CUBIC)
        if upscale != 1:
            rot = cv2.resize(rot, None, fx=upscale, fy=upscale, interpolation=cv2.INTER_CUBIC)
        tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
        tmp.close()
        cv2.imwrite(tmp.name, rot)
        try:
            words = _ocr_tsv(tmp.name)
        finally:
            try:
                os.remove(tmp.name)
            except OSError:
                pass
        if not words:
            continue
        Mi = cv2.invertAffineTransform(M)
        for (txt, x, y, ww, hh, conf) in words:
            if not _match_keyword(txt, keywords):
                continue
            x, y, ww, hh = x / upscale, y / upscale, ww / upscale, hh / upscale
            pts = np.array([[x, y], [x + ww, y], [x + ww, y + hh], [x, y + hh]], dtype='float32')
            back = cv2.transform(pts.reshape(-1, 1, 2), Mi).reshape(-1, 2)
            x0 = int(max(0, back[:, 0].min()))
            y0 = int(max(0, back[:, 1].min()))
            x1 = int(min(w, back[:, 0].max()))
            y1 = int(min(h, back[:, 1].max()))
            if x1 - x0 < 6 or y1 - y0 < 6:
                continue
            hits.append({'box': [x0, y0, x1 - x0, y1 - y0], 'text': txt,
                         'conf': conf, 'via': 'rot-ocr'})
    return hits


def detect_watermark_boxes(bgr, keywords=(), sweep: bool = True, template_path: str = '',
                            angles=(-45, -35, -25, -15, 15, 25, 35, 45)):
    """单帧水印检测：关键字 OCR + 旋转扫描 + 模板匹配。"""
    import cv2
    import numpy as np
    h, w = bgr.shape[:2]
    boxes = []
    tmp = tempfile.NamedTemporaryFile(suffix='.png', delete=False)
    tmp.close()
    up = cv2.resize(bgr, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    cv2.imwrite(tmp.name, up)
    try:
        words = _ocr_tsv(tmp.name)
    finally:
        try:
            os.remove(tmp.name)
        except OSError:
            pass
    for (txt, x, y, ww, hh, conf) in words:
        if not _match_keyword(txt, keywords):
            continue
        boxes.append({'box': [x // 2, y // 2, ww // 2, hh // 2], 'text': txt,
                      'conf': conf, 'via': 'ocr'})
    if sweep and keywords:
        boxes += _rotated_ocr_hits(bgr, keywords, angles)
    if template_path and os.path.exists(template_path):
        tmpl = cv2.imread(template_path)
        if tmpl is not None:
            g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY)
            for ang in angles + (0,):
                M = cv2.getRotationMatrix2D((tmpl.shape[1] / 2.0, tmpl.shape[0] / 2.0), ang, 1.0)
                t = cv2.warpAffine(tmpl, M, (tmpl.shape[1], tmpl.shape[0]), flags=cv2.INTER_CUBIC)
                if t.shape[0] >= g.shape[0] or t.shape[1] >= g.shape[1]:
                    continue
                res = cv2.matchTemplate(g, cv2.cvtColor(t, cv2.COLOR_BGR2GRAY),
                                        cv2.TM_CCOEFF_NORMED)
                ys, xs = np.where(res > 0.62)
                for x, y in zip(xs, ys):
                    boxes.append({'box': [int(x), int(y), int(t.shape[1]), int(t.shape[0])],
                                  'text': 'template', 'conf': round(float(res[y, x]), 2),
                                  'via': 'template'})
    return _merge_boxes(boxes)


def _merge_boxes(hits, pad: int = 3, iou_thr: float = 0.25):
    out = []
    for hit in hits:
        x, y, w, h = hit['box']
        x0, y0 = max(0, x - pad), max(0, y - pad)
        x1, y1 = x + w + pad, y + h + pad
        merged = False
        for o in out:
            ox0, oy0, ox1, oy1 = o['box']
            ix = max(0, min(x1, ox1) - max(x0, ox0))
            iy = max(0, min(y1, oy1) - max(y0, oy0))
            inter = ix * iy
            union = (x1 - x0) * (y1 - y0) + (ox1 - ox0) * (oy1 - oy0) - inter
            if union > 0 and inter / union > iou_thr:
                merged = True
                break
        if not merged:
            out.append({'box': [x0, y0, x1 - x0, y1 - y0], 'text': hit.get('text', ''),
                        'via': hit.get('via', ''), 'conf': hit.get('conf', 0)})
    return out


def _inpaint(bgr, boxes, radius: int = 5):
    """按 (x0, y0, x1, y1) 像素框修补（与 --wm-rect 文档一致）。

    注意：detect_watermark_boxes() 返回的是 (x, y, w, h)，调用方需先转换。
    """
    import cv2
    import numpy as np
    if not boxes:
        return bgr, []
    h, w = bgr.shape[:2]
    mask = np.zeros((h, w), dtype=np.uint8)
    for (x0, y0, x1, y1) in boxes:
        x0, y0 = max(0, int(x0)), max(0, int(y0))
        x1, y1 = min(w, int(x1)), min(h, int(y1))
        if x1 > x0 and y1 > y0:
            mask[y0:y1, x0:x1] = 255
    if not _have_cv2():
        return bgr, []
    return cv2.inpaint(bgr, mask, radius, cv2.INPAINT_TELEA), boxes


def remove_watermarks_batch(frames, keywords=(), sweep: bool = True, rects=(),
                             template_path: str = '', static_corner: bool = True):
    """
    批量去水印。

    frames: [BGR ndarray]
    rects : [(x0,y0,x1,y1)] 像素坐标手动框（agent 目视补的漏网水印）
    返回 (clean_frames, report)
    """
    report = {'corner_logos': [], 'per_frame': [], 'keywords': list(keywords)}
    if not frames:
        return frames, report
    h, w = frames[0].shape[:2]
    corner_boxes = []
    if static_corner:
        for label, (cx, cy, cw, ch), iou in detect_static_corner_logos(frames):
            corner_boxes.append([int(cx * w), int(cy * h),
                               int((cx + cw) * w), int((cy + ch) * h)])
            report['corner_logos'].append({'corner': label, 'iou': iou})
    clean_frames = []
    for idx, bgr in enumerate(frames):
        boxes = list(corner_boxes)
        hits = detect_watermark_boxes(bgr, keywords=keywords, sweep=sweep,
                                      template_path=template_path)
        # 检测结果给的是 (x, y, w, h)，统一转成 (x0, y0, x1, y1)
        boxes += [(int(h['box'][0]), int(h['box'][1]),
                   int(h['box'][0]) + int(h['box'][2]), int(h['box'][1]) + int(h['box'][3]))
                  for h in hits]
        # rects 可以是 list（所有帧通用）或 dict {帧序号: [rect, ...]}（逐帧指定）
        if isinstance(rects, dict):
            per_frame = rects.get(idx, []) or []
        else:
            per_frame = rects or []
        for r in per_frame:
            if len(r) == 4:
                boxes.append(tuple(int(v) for v in r))
        clean, used = _inpaint(bgr, boxes)
        clean_frames.append(clean)
        report['per_frame'].append({'index': idx, 'removed': len(used),
                                    'boxes': [[int(v) for v in b] for b in used]})
    return clean_frames, report


def crop_subtitle_band(bgr, keep_ratio: float = 0.84):
    """裁掉底部烧录字幕带。"""
    h, w = bgr.shape[:2]
    new_h = int(h * keep_ratio)
    return bgr[:new_h, :], new_h


def crop_frame(img, crop):
    """按归一化坐标 [x, y, w, h] 裁剪单帧，用于突出动作主体。"""
    h, w = img.shape[:2]
    try:
        x, y, cw, ch = (float(v) for v in crop)
    except (TypeError, ValueError):
        return img
    x0 = max(0, min(w - 1, int(round(x * w))))
    y0 = max(0, min(h - 1, int(round(y * h))))
    x1 = max(x0 + 1, min(w, int(round((x + cw) * w))))
    y1 = max(y0 + 1, min(h, int(round((y + ch) * h))))
    return img[y0:y1, x0:x1]


# ------------------------------------------------------------------
# 视频取帧
# ------------------------------------------------------------------
def sample_frames(video_path: str, fps: float = 1.0):
    """解码视频为逐秒帧，返回 [(timestamp_sec, bgr)]。整段顺序解码，避免分片 seek 偏移。"""
    import cv2
    tmpdir = tempfile.mkdtemp(prefix='cardframes_')
    try:
        cmd = ['ffmpeg', '-y', '-i', video_path, '-vf', 'fps=%s' % fps, '-q:v', '3',
               os.path.join(tmpdir, 'f_%05d.jpg')]
        subprocess.run(cmd, capture_output=True, timeout=1800)
        files = sorted(os.listdir(tmpdir))
        out = []
        for i, fn in enumerate(files):
            path = os.path.join(tmpdir, fn)
            img = cv2.imread(path)
            if img is None:
                continue
            out.append((round(i / fps, 3), img))
        return out
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def select_frames(frames, count: int = 5, min_gap: float = 8.0):
    """
    按运动能量挑选动作关键帧（演示中的画面变化大，讲解画面变化小）。
    frames: [(ts, bgr)]；返回 [(ts, bgr)]，时间上至少间隔 min_gap 秒。
    """
    import cv2
    import numpy as np
    if len(frames) < 2:
        return list(frames)
    greys = []
    for _, img in frames:
        small = img[::6, ::6]
        greys.append(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY).astype(np.int16))
    energy = []
    for i in range(1, len(frames)):
        diff = np.abs(greys[i] - greys[i - 1]).mean()
        energy.append((float(diff), frames[i][0], frames[i][1]))
    energy.sort(key=lambda t: -t[0])
    picked = []
    for sc, ts, img in energy:
        if all(abs(ts - p[0]) >= min_gap for p in picked):
            picked.append((ts, img))
        if len(picked) >= count:
            break
    picked.sort(key=lambda t: t[0])
    return picked


def extract_frames_at(video_path: str, timestamps):
    """按指定秒数精确取帧，返回 {round(ts, 3): bgr}。用于训练卡指定动作瞬间。"""
    import cv2
    wanted = sorted({round(float(t), 3) for t in timestamps})
    out = {}
    cap = cv2.VideoCapture(video_path)
    if not cap.isOpened():
        return out
    try:
        for ts in wanted:
            cap.set(cv2.CAP_PROP_POS_MSEC, max(0.0, ts) * 1000)
            ok, img = cap.read()
            if ok and img is not None:
                out[ts] = img
    finally:
        cap.release()
    return out


# ------------------------------------------------------------------
# HTML / PDF 渲染
# ------------------------------------------------------------------
def render_photo_html(context: dict, template_dir: str = None, style: str = None) -> str:
    """渲染照片卡（图文笔记用）：大图网格 + 说明 + 声明页尾。"""
    import jinja2
    if template_dir is None:
        template_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(template_dir),
                             trim_blocks=True, lstrip_blocks=True)
    tpl = env.get_template('card_photo.html.j2')
    ctx = dict(context)
    chosen = normalize_card_style(style or ctx.get('card_style', CARD_STYLE_DEFAULT))
    lang = str(ctx.get('card_lang') or ctx.get('lang') or 'zh').lower()
    card_lang = 'en' if lang.startswith('en') else 'zh'
    ctx['card_style'] = chosen
    ctx['card_style_label'] = CARD_STYLE_LABELS.get(chosen, '')
    ctx['card_lang'] = card_lang
    ctx.setdefault('personal_use_notice', PERSONAL_USE_NOTICE_EN if card_lang == 'en' else PERSONAL_USE_NOTICE)
    ctx.setdefault('copyright_notice', COPYRIGHT_NOTICE_EN if card_lang == 'en' else COPYRIGHT_NOTICE)
    ctx.setdefault('card_disclaimer', CARD_DISCLAIMER_EN if card_lang == 'en' else CARD_DISCLAIMER)
    ctx.setdefault('version', CARD_VERSION)
    ctx.setdefault('badges', [])
    ctx.setdefault('photos', [])
    ctx.setdefault('tips', [])
    ctx.setdefault('source_lines', [])
    return tpl.render(**ctx)


_IMAGE_MIME = {
    'jpg': 'image/jpeg', 'jpeg': 'image/jpeg', 'png': 'image/png',
    'gif': 'image/gif', 'webp': 'image/webp', 'svg': 'image/svg+xml',
}


def embed_local_images(src_html_path: str, out_html_path: str = None) -> str:
    """把 HTML 里引用的本地图片内联成 base64 data URI。

    使用**原始字节**（不重新编码、不缩放）→ 画质与源文件完全一致；
    产物是单文件 HTML，可单独分发/打印。
    返回写入的 HTML 路径。
    """
    import base64
    with open(src_html_path, 'r', encoding='utf-8') as f:
        html = f.read()
    base = os.path.dirname(os.path.abspath(src_html_path))

    def _repl(m):
        prefix, rel, quote = m.group(1), m.group(2), m.group(3)
        if rel.startswith('data:'):
            return m.group(0)
        path = os.path.join(base, rel)
        if not os.path.isfile(path):
            return m.group(0)
        ext = os.path.splitext(path)[1].lower().lstrip('.')
        mime = _IMAGE_MIME.get(ext, 'application/octet-stream')
        with open(path, 'rb') as fh:
            b64 = base64.b64encode(fh.read()).decode('ascii')
        # 必须把收尾引号一起写回，否则 data URI 会吞掉后续属性
        return '%sdata:%s;base64,%s%s' % (prefix, mime, b64, quote)

    pattern = r'(src=")([^":]+?\.(?:jpg|jpeg|png|gif|webp|svg))(")'
    out = re.sub(pattern, _repl, html, flags=re.IGNORECASE)
    dst = out_html_path or src_html_path
    with open(dst, 'w', encoding='utf-8') as f:
        f.write(out)
    return dst


def render_card_html(context: dict, template_dir: str = None, style: str = None) -> str:
    import jinja2
    if template_dir is None:
        template_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'templates')
    env = jinja2.Environment(loader=jinja2.FileSystemLoader(template_dir),
                             trim_blocks=True, lstrip_blocks=True)
    tpl = env.get_template('train_card.html.j2')
    ctx = dict(context)
    chosen = normalize_card_style(style or ctx.get('card_style', CARD_STYLE_DEFAULT))
    lang = str(ctx.get('card_lang') or ctx.get('lang') or 'zh').lower()
    card_lang = 'en' if lang.startswith('en') else 'zh'
    ctx['card_style'] = chosen
    ctx['card_style_label'] = CARD_STYLE_LABELS.get(chosen, '')
    ctx['card_lang'] = card_lang
    ctx.setdefault('personal_use_notice', PERSONAL_USE_NOTICE_EN if card_lang == 'en' else PERSONAL_USE_NOTICE)
    ctx.setdefault('copyright_notice', COPYRIGHT_NOTICE_EN if card_lang == 'en' else COPYRIGHT_NOTICE)
    ctx.setdefault('card_disclaimer', CARD_DISCLAIMER_EN if card_lang == 'en' else CARD_DISCLAIMER)
    ctx.setdefault('version', CARD_VERSION)
    ctx.setdefault('badges', [])
    ctx.setdefault('exercises', [])
    ctx.setdefault('tips', [])
    ctx.setdefault('source_lines', [])
    ctx.setdefault('plan', [])
    ctx.setdefault('levels', [])
    return tpl.render(**ctx)


def render_pdf(html_path: str, pdf_path: str,
               scales=(1.0, 0.97, 0.94, 0.91, 0.88, 0.85, 0.82, 0.79, 0.76, 0.73, 0.70)):
    """
    用 Chromium 渲染 A4 PDF；自动收缩 scale 直到单页。
    返回实际使用的 scale。
    """
    import asyncio
    from playwright.async_api import async_playwright
    try:
        from pypdf import PdfReader
    except Exception:
        PdfReader = None

    async def _run():
        async with async_playwright() as p:
            browser = None
            launch_args = {'headless': True, 'args': ['--no-sandbox']}
            channel = os.environ.get('CARD_BROWSER_CHANNEL', '').strip()
            candidates = [channel] if channel else [None, 'chrome', 'msedge']
            last_error = None
            for candidate in candidates:
                try:
                    kwargs = dict(launch_args)
                    if candidate:
                        kwargs['channel'] = candidate
                    browser = await p.chromium.launch(**kwargs)
                    break
                except Exception as e:
                    last_error = e
                    continue
            if browser is None:
                raise RuntimeError(
                    '无法启动 Chromium/Chrome/Edge；请安装 Playwright Chromium '
                    '（playwright install chromium）或系统 Chrome/Edge。'
                ) from last_error
            page = await browser.new_page(viewport={'width': 794, 'height': 1123})
            await page.goto('file://' + os.path.abspath(html_path), wait_until='networkidle')
            await page.wait_for_timeout(600)
            for sc in scales:
                await page.pdf(path=pdf_path, print_background=True,
                               prefer_css_page_size=True, scale=sc)
                if PdfReader is None:
                    await browser.close()
                    return sc
                pages = len(PdfReader(pdf_path).pages)
                if pages <= 1:
                    await browser.close()
                    return sc
            await browser.close()
            return scales[-1]

    return asyncio.run(_run())


# ------------------------------------------------------------------
# 构建训练卡
# ------------------------------------------------------------------
def _normalize_photo_sources(photos, out_dir: str) -> list:
    """把图片路径归一到 <out_dir>/card_img/ 下，返回处理后的 photos。

    - 已经是 <out_dir> 内的相对路径 → 原样保留
    - 绝对路径或相对当前工作目录的路径 → 复制进 card_img/ 并改写 src
    - 远程 URL（http/https/data:）→ 原样保留
    """
    import shutil
    out = []
    img_dir = os.path.join(out_dir, 'card_img')
    for ph in photos or []:
        if not isinstance(ph, dict):
            continue
        item = dict(ph)
        src = str(item.get('src', '') or '')
        if src and not src.startswith(('http://', 'https://', 'data:')):
            if os.path.isfile(os.path.join(out_dir, src)):
                pass  # 已就位
            else:
                cand = os.path.abspath(src)
                if os.path.isfile(cand):
                    os.makedirs(img_dir, exist_ok=True)
                    dst = os.path.join(img_dir, os.path.basename(cand))
                    if os.path.abspath(cand) != os.path.abspath(dst):
                        shutil.copyfile(cand, dst)
                    item['src'] = 'card_img/' + os.path.basename(cand)
        out.append(item)
    return out


def _build_photo_card(content: dict, out_dir: str, source_url: str = '',
                       card_style: str = CARD_STYLE_DEFAULT, lang: str = 'zh',
                       embed_images: bool = False) -> dict:
    """构建照片卡（图文笔记）：图片原样入卡，可选把图片内联进 HTML。

    content['photos'] = [{'src': 'card_img/photo_01.jpg', 'caption': '...'}]
    """
    os.makedirs(out_dir, exist_ok=True)
    style = normalize_card_style(card_style)
    card_lang = 'en' if str(lang or 'zh').lower().startswith('en') else 'zh'
    ctx = {
        'title': content.get('title', '图片卡'),
        'title_accent': content.get('title_accent', ''),
        'subtitle': content.get('subtitle', ''),
        'eyebrow': content.get('eyebrow', 'PHOTO CARD / 图片卡'),
        'badges': content.get('badges', []),
        'hero_quote': content.get('hero_quote', ''),
        'hero_note': content.get('hero_note', ''),
        'hero_stat': content.get('hero_stat', ''),
        'hero_stat_label': content.get('hero_stat_label', ''),
        'photos': _normalize_photo_sources(content.get('photos', []), out_dir),
        'photos_per_row': int(content.get('photos_per_row', 4) or 4),
        'photo_note': content.get('photo_note', ''),
        'personal_use_notice': content.get('personal_use_notice') or (
            PERSONAL_USE_NOTICE_EN if card_lang == 'en' else PERSONAL_USE_NOTICE),
        'tips': content.get('tips', []),
        'tips_title': content.get('tips_title', '说明'),
        'warn': content.get('warn', ''),
        'source_lines': content.get('source_lines', []),
        'card_disclaimer': content.get('card_disclaimer') or (
            CARD_DISCLAIMER_EN if card_lang == 'en' else CARD_DISCLAIMER
        ),
        'copyright_notice': COPYRIGHT_NOTICE_EN if card_lang == 'en' else COPYRIGHT_NOTICE,
        'card_style': style,
        'card_lang': card_lang,
    }
    html = render_photo_html(ctx, style=style)
    html_path = os.path.join(out_dir, 'card.html')
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html)
    if embed_images:
        html_path = embed_local_images(
            html_path, os.path.join(out_dir, 'card_embedded.html'))
    pdf_path = os.path.join(out_dir, content.get('pdf_name', '图片卡.pdf'))
    scale = render_pdf(html_path, pdf_path)
    return {
        'pdf': pdf_path,
        'html': html_path,
        'embedded': bool(embed_images),
        'pdf_scale': scale,
        'card_style': style,
        'card_style_label': CARD_STYLE_LABELS.get(style, ''),
        'card_lang': card_lang,
        'photos': len(content.get('photos', [])),
        'personal_use_notice': ctx['personal_use_notice'],
    }


def build_card(video_path: str, content: dict, out_dir: str, source_url: str = '',
               keywords=(), wm_rects=(), template_path: str = '',
               remove_wm: bool = True, subtitle_ratio: float = 0.84,
               hero_frame=None, max_frames: int = 1200,
               card_style: str = CARD_STYLE_DEFAULT, lang: str = 'zh',
               embed_images: bool = False):
    """
    构建训练卡：抽帧 → 去水印 → HTML → A4 单页 PDF。

    content: {
        'title','subtitle','title_accent','badges','tips','tips_title','warn',
        'hero_quote','hero_note','hero_stat','hero_stat_label','hero_mark',
        'source_lines','plan','levels',
        'exercises': [{'name','en','goal','dose','dose_note','points','advance','frame'(秒)}]
    }
    card_style: A / B / C / D；默认 B（教练板）。
    返回 dict：pdf/html/图片路径 + 去水印报告 + 实际版式
    """
    import cv2
    os.makedirs(out_dir, exist_ok=True)
    img_dir = os.path.join(out_dir, 'card_img')
    os.makedirs(img_dir, exist_ok=True)
    # 清掉上次构建残留的 frame_*.jpg（否则会被当成新素材一起交付）
    for stale in glob.glob(os.path.join(img_dir, 'frame_*.jpg')):
        try:
            os.remove(stale)
        except OSError:
            pass
    # 照片卡（图文笔记）：没有动作/剂量，直接走图片网格渲染
    if content.get('photos'):
        return _build_photo_card(content, out_dir, source_url=source_url,
                                 card_style=card_style, lang=lang,
                                 embed_images=embed_images)
    img_dir = os.path.join(out_dir, 'card_img')
    os.makedirs(img_dir, exist_ok=True)
    style = normalize_card_style(card_style)
    card_lang = 'en' if str(lang or 'zh').lower().startswith('en') else 'zh'

    exercises = list(content.get('exercises') or [])
    wanted = []
    for ex in exercises:
        f = ex.get('frame')
        if f is not None:
            wanted.append(float(f))
    hero_ts = float(hero_frame) if hero_frame is not None else None
    if hero_ts is None and content.get('hero_frame') is not None:
        try:
            hero_ts = float(content.get('hero_frame'))
        except (TypeError, ValueError):
            hero_ts = None

    need = sorted(set(wanted + ([hero_ts] if hero_ts is not None else [])))
    frames_by_ts = extract_frames_at(video_path, need) if need else {}

    # 裁字幕带
    ordered = [frames_by_ts[ts] for ts in sorted(frames_by_ts)]
    # 统一以 RGB 在内存中流转（OCR 需要 RGB 通道序），写盘前再转回 BGR。
    # 修复：此前在 imwrite 前做了一次多余的 RGB->BGR 交换，导致落盘图片红蓝通道互换。
    clean_list = []
    for img in ordered:
        img = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        cropped, _ = crop_subtitle_band(img, subtitle_ratio)
        clean_list.append(cropped)

    report = {'removed': 0, 'corner_logos': [], 'per_frame': [], 'limb_coverage': []}
    if remove_wm and clean_list:
        cleaned, report = remove_watermarks_batch(list(clean_list), keywords=keywords,
                                                   sweep=True, rects=wm_rects,
                                                   template_path=template_path)
        clean_list = list(cleaned)
    else:
        report = {'removed': 0, 'corner_logos': [], 'per_frame': [], 'skipped': True}

    # 肢体部位覆盖检查：截图必须完整展示动作涉及的主要部位
    try:
        from .limb_check import audit_card_images
        coverage = audit_card_images(exercises)
    except Exception:
        coverage = []
    report['limb_coverage'] = coverage
    for item in coverage:
        if item.get('issues'):
            print('[CARD][覆盖检查] #%s %s（%s）：%s' % (
                item.get('index'), item.get('name'), item.get('part'),
                '；'.join(item.get('issues') or [])), file=sys.stderr)

    ts_list = sorted(frames_by_ts.keys())
    path_by_ts = {}
    ex_path_by_ts = {}
    crops_by_ts = {}
    for ex in exercises:
        f = ex.get('frame')
        if f is not None and ex.get('crop'):
            crops_by_ts.setdefault(round(float(f), 3), ex['crop'])
    for ts, img in zip(ts_list, clean_list):
        fn = os.path.join(img_dir, 'frame_%03d.jpg' % int(round(ts)))
        cv2.imwrite(fn, cv2.cvtColor(img, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])
        path_by_ts[ts] = os.path.basename(fn)
        crop = crops_by_ts.get(ts)
        if crop:
            cfn = os.path.join(img_dir, 'frame_%03d_crop.jpg' % int(round(ts)))
            cimg = crop_frame(img, crop)
            cv2.imwrite(cfn, cv2.cvtColor(cimg, cv2.COLOR_RGB2BGR), [int(cv2.IMWRITE_JPEG_QUALITY), 92])
            ex_path_by_ts[ts] = os.path.basename(cfn)
        else:
            ex_path_by_ts[ts] = path_by_ts[ts]

    ctx_ex = []
    for ex in exercises:
        f = ex.get('frame')
        e = dict(ex)
        if f is not None:
            key = round(float(f), 3)
            e['image'] = 'card_img/' + ex_path_by_ts.get(key, '')
        elif not e.get('image'):
            e['image'] = ''
        ctx_ex.append(e)

    hero_name = ''
    if hero_ts is not None and round(hero_ts, 3) in path_by_ts:
        hero_name = 'card_img/' + path_by_ts[round(hero_ts, 3)]
    elif content.get('hero_image'):
        # 图文来源（微信公众号等）无视频：直接用 content 里给的图片路径（相对 card.html）
        hero_name = content['hero_image']

    ctx = {
        'title': content.get('title', '训练卡'),
        'title_accent': content.get('title_accent', ''),
        'subtitle': content.get('subtitle', ''),
        'eyebrow': content.get('eyebrow', 'TRAINING CARD / 训练卡'),
        'badges': content.get('badges', []),
        'hero_image': hero_name,
        'hero_quote': content.get('hero_quote', ''),
        'hero_note': content.get('hero_note', ''),
        'hero_mark': content.get('hero_mark', 'ISO'),
        'hero_stat': content.get('hero_stat', ''),
        'hero_stat_label': content.get('hero_stat_label', ''),
        'exercises': ctx_ex,
        'tips': content.get('tips', []),
        'tips_title': content.get('tips_title', '执行要点'),
        'warn': content.get('warn', ''),
        'plan': content.get('plan', []),
        'plan_title': content.get('plan_title', '本周安排'),
        'levels': content.get('levels', []),
        'levels_title': content.get('levels_title', '自测等级'),
        'source_lines': content.get('source_lines', []),
        'card_disclaimer': content.get('card_disclaimer') or (
            CARD_DISCLAIMER_EN if card_lang == 'en' else CARD_DISCLAIMER
        ),
        'personal_use_notice': PERSONAL_USE_NOTICE_EN if card_lang == 'en' else PERSONAL_USE_NOTICE,
        'copyright_notice': COPYRIGHT_NOTICE_EN if card_lang == 'en' else COPYRIGHT_NOTICE,
        'card_style': style,
        'card_lang': card_lang,
    }
    html = render_card_html(ctx, style=style)
    html_path = os.path.join(out_dir, 'card.html')
    with open(html_path, 'w', encoding='utf-8') as f:
        f.write(html)
    pdf_path = os.path.join(out_dir, content.get('pdf_name', '训练卡.pdf'))
    scale = render_pdf(html_path, pdf_path)
    return {
        'pdf': pdf_path,
        'html': html_path,
        'images': os.path.join(out_dir, 'card_img'),
        'watermark_report': report,
        'pdf_scale': scale,
        'card_style': style,
        'card_style_label': CARD_STYLE_LABELS.get(style, ''),
        'card_lang': card_lang,
        'personal_use_notice': ctx['personal_use_notice'],
    }


# ------------------------------------------------------------------
# CLI
# ------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description='训练卡构建器（教学题材精华 → 可打印训练卡）')
    ap.add_argument('--video', default='', help='本地视频文件（抽帧用）；图文来源可省略，改由 --content 的 image / hero_image 指定图片')
    ap.add_argument('--content', required=True, help='卡片内容 JSON（动作/剂量/要点）')
    ap.add_argument('--out', required=True, help='输出目录')
    ap.add_argument('--source-url', default='', help='原始链接（写入页尾出处）')
    ap.add_argument('--keywords', default='', help='水印关键字，逗号分隔（如 GYMZONE,bilibili）')
    ap.add_argument('--wm-rect', default='', help='手动水印框 x0,y0,x1,y1（像素，逗号分隔，可重复）')
    ap.add_argument('--wm-template', default='', help='水印模板图（多角度匹配）')
    ap.add_argument('--no-watermark', action='store_true', help='不去水印')
    ap.add_argument('--subtitle-ratio', type=float, default=0.84, help='保留画面高度比例（裁掉底部字幕带）')
    ap.add_argument('--hero-frame', default='', help='横幅帧时间（秒）')
    ap.add_argument('--card-style', type=str.upper, default=CARD_STYLE_DEFAULT, choices=['A', 'B', 'C', 'D'],
                    help='卡片版式：A=杂志编辑 / B=教练板（默认）/ C=训练手帐 / D=瑞士极简')
    ap.add_argument('--lang', choices=['zh', 'en'], default='zh', help='卡片语言：zh=中文（默认）/ en=English')
    ap.add_argument('--detect-only', action='store_true', help='只做题材检测，不生成卡片')
    ap.add_argument('--embed-images', action='store_true',
                    help='把图片以 base64 内联进 HTML（原始字节，不重编码 → 画质不变；产出单文件 HTML）')
    args = ap.parse_args()

    with open(args.content, encoding='utf-8') as f:
        content = json.load(f)

    if args.detect_only:
        text = content.get('transcript') or content.get('text') or ''
        cand = detect_card_candidate(text)
        print(json.dumps(cand, ensure_ascii=False, indent=2))
        return

    rects = {}
    for part in args.wm_rect.split(';'):
        part = part.strip()
        if not part:
            continue
        if ':' in part:
            idx_s, _, coord_s = part.partition(':')
            try:
                idx = int(idx_s)
            except ValueError:
                continue
            vals = [int(v) for v in coord_s.split(',')]
            if len(vals) == 4:
                rects.setdefault(idx, []).append(tuple(vals))
        else:
            vals = [int(v) for v in part.split(',')]
            if len(vals) == 4:
                rects.setdefault(-1, []).append(tuple(vals))
    if -1 in rects:
        common = rects.pop(-1)
        for i in range(200):
            rects.setdefault(i, []).extend(common)
    keywords = [k.strip() for k in args.keywords.split(',') if k.strip()]

    if args.source_url:
        content.setdefault('source_lines', []).append('原始链接：' + args.source_url)

    if not args.video and not content.get('photos'):
        print('[CARD] 需要 --video（训练卡）或 --content 里的 photos（照片卡）', file=sys.stderr)
        sys.exit(2)

    res = build_card(args.video, content, args.out, source_url=args.source_url,
                     keywords=keywords, wm_rects=rects, template_path=args.wm_template,
                     remove_wm=not args.no_watermark, subtitle_ratio=args.subtitle_ratio,
                     hero_frame=args.hero_frame or None, card_style=args.card_style,
                     lang=args.lang, embed_images=args.embed_images)
    print(json.dumps({k: v for k, v in res.items() if k != 'watermark_report'},
                     ensure_ascii=False, indent=2))
    print('watermark_report:', json.dumps(res.get('watermark_report', {}), ensure_ascii=False)[:600])


if __name__ == '__main__':
    main()
