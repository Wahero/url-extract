"""Convert a structured extraction result into training-card content JSON.

This is a best-effort bridge from the `structured` skeleton to the card builder.
It keeps the same keys accepted by `card_builder.build_card()` and never requires
the Agent to hand-write `card_content.json` when `--card auto` is used.
"""
from __future__ import annotations

import re

from . import structured as st

_DOSE_GROUP_KINDS = {"组数", "轮次"}
_DOSE_DURATION_KINDS = {"秒数", "时长区间", "时长", "组×秒", "轮×秒"}
# 字幕时间点通常落在动作标题卡上；往后挪一点，取实际演示画面。
_FRAME_OFFSET_SEC = 2.5


def _first_sentence(text: str, limit: int = 90) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    parts = re.split(r"[。！？!?\n]", text)
    first = next((p.strip() for p in parts if p.strip()), "")
    return first[:limit]


def _split_title(title: str) -> tuple[str, str]:
    """Split a long title at the last comma/colon when the suffix is short."""
    title = (title or "").strip()
    if not title:
        return "训练卡", ""
    for sep in ("，", ",", "：", ":"):
        if sep in title:
            base, suffix = title.rsplit(sep, 1)
            suffix = suffix.strip()
            if 0 < len(suffix) <= 24:
                return base.strip() + sep, suffix
    return title, ""


def _combine_dose(doses: list) -> tuple[str, str]:
    """Return (primary dose, note) with group/round + duration combined."""
    cleaned = st._clean_action_doses(doses or [])
    if not cleaned:
        return "按原文剂量", ""
    combined = next((d for d in cleaned if d.get("kind") in ("组×秒", "轮×秒")), None)
    if combined:
        note = "；".join(d["raw"] for d in cleaned if d is not combined)[:80]
        return combined["raw"], note
    group = next((d for d in cleaned if d.get("kind") in _DOSE_GROUP_KINDS), None)
    duration = next((d for d in cleaned if d.get("kind") in _DOSE_DURATION_KINDS), None)
    if group and duration and group is not duration:
        note = "；".join(
            d["raw"] for d in cleaned if d is not group and d is not duration
        )[:80]
        return f"{group['raw']} × {duration['raw']}", note
    primary = cleaned[0]
    note = "；".join(d["raw"] for d in cleaned[1:3])[:80]
    return primary["raw"], note


def _parse_time(value) -> float | None:
    match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*s", str(value or ""))
    return float(match.group(1)) if match else None


def _action_frame_times(data: dict, actions: list) -> dict:
    """Match action names to subtitle cue times so auto cards can use real frames."""
    subtitle = data.get("subtitle") or {}
    items = subtitle.get("items") if isinstance(subtitle, dict) else None
    if not isinstance(items, list):
        return {}
    out = {}
    for action in actions:
        name = (action.get("name") or "").strip()
        if not name:
            continue
        variants = [name]
        stripped = re.sub(r"(训练|保持|动作|式)$", "", name).strip()
        if stripped and stripped != name:
            variants.append(stripped)
        for item in items:
            if not isinstance(item, dict):
                continue
            content = str(item.get("content") or "")
            if any(v and v in content for v in variants):
                ts = _parse_time(item.get("from"))
                if ts is not None:
                    out[name] = round(ts + _FRAME_OFFSET_SEC, 3)
                break
    return out


def _exercise_rows(skeleton: dict) -> list:
    text = skeleton.get("transcript", "")
    actions = skeleton.get("fields", {}).get("actions", [])
    segs = st.segment_by_actions(text, actions)
    all_sents = st.split_sentences(text)
    rows = []
    for seg in segs:
        sents = st.split_sentences(seg.get("segment", ""))
        doses = st.extract_doses(seg.get("segment", ""), require_cue=True)
        if not doses:
            for sent in all_sents:
                if seg.get("name") in sent:
                    doses += st.extract_doses(sent, require_cue=True)
        dose, dose_note = _combine_dose(doses)

        long_sents = [s for s in sents if len(s) >= 12] or sents
        key = next((
            s for s in long_sents
            if any(w in s for w in (
                "关键", "要点", "提示", "注意", "正确", "发力",
                "落地", "同时", "背", "蹲", "撑", "推", "跳",
            ))
        ), "")
        if not key and sents:
            key = sents[0]
        error = st._pick_by_priority(long_sents, st.ERROR_PATTERNS)
        if error == key:
            error = ""
        progress = st._pick_by_priority(long_sents, st.PROGRESS_PATTERNS)
        if not progress:
            progress = next((
                s for s in sents
                if re.search(r"[?？]$", s) and any(w in s for w in ("太难", "太简单"))
            ), "")

        points = [p for p in (key, error) if p][:2]
        advance = progress or (error if error not in points else "")
        rows.append({
            "name": seg.get("name", "动作"),
            "en": "",
            "goal": "",
            "dose": dose,
            "dose_note": dose_note,
            "points": points or ["按原文动作要领执行。"],
            "advance": advance,
        })
    return rows


def build_card_content(data: dict) -> dict:
    """Build card content from an extraction result (with or without skeleton)."""
    from . import structured as st

    skeleton = data.get("structured") or st.build_skeleton(data)
    if not isinstance(skeleton, dict):
        skeleton = st.build_skeleton(data)
    fields = skeleton.get("fields", {}) or {}
    exercises = _exercise_rows(skeleton)
    frame_times = _action_frame_times(data, fields.get("actions", []) or [])
    for ex in exercises:
        ts = frame_times.get(ex.get("name"))
        if ts is not None:
            ex["frame"] = ts
    title, title_accent = _split_title(data.get("title", ""))
    profile = skeleton.get("profile", {}) or {}
    plan = [
        {"day": p.get("day", ""), "text": p.get("content", "")}
        for p in fields.get("weekly_plan", []) or []
    ]
    levels = [
        {"range": lv.get("threshold", ""), "text": lv.get("context", "")}
        for lv in fields.get("levels", []) or []
    ]
    safety = list(fields.get("safety", []) or [])
    tips = safety[:4] or ["按原文剂量与自测等级训练。"]
    warn = ""

    training_days = sum(1 for p in plan if p["text"] and "休息" not in p["text"])
    badges = []
    if exercises:
        badges.append({"text": f"{len(exercises)} 个动作"})
    if training_days:
        badges.append({"text": f"每周 {training_days} 次"})
    if levels:
        badges.append({"text": "自测分级", "ghost": True})

    owner = data.get("owner") or {}
    owner_name = owner.get("name", "") if isinstance(owner, dict) else ""
    source = data.get("source", "视频")
    subtitle = data.get("subtitle") or {}
    sub_source = subtitle.get("lan") or subtitle.get("note") or "未提供字幕"
    source_lines = [f"<b>来源</b>：{source} · {owner_name}".strip(" ·")]
    if data.get("url"):
        source_lines.append(f"<b>链接</b>：{data['url']}")
    source_lines.append(f"<b>字幕</b>：{sub_source}")

    return {
        "title": title,
        "title_accent": title_accent,
        "subtitle": (
            f"{len(exercises)} 个动作"
            + (f" · 每周 {training_days} 次" if training_days else "")
            + " · 按剂量与自测等级训练"
        ) if exercises else "按原文剂量与自测等级训练",
        "eyebrow": f"TRAINING CARD / {profile.get('label', '训练卡')}",
        "hero_mark": "ISO" if profile.get("domain") == "sports" else "TC",
        "hero_quote": _first_sentence(data.get("desc", "")),
        "hero_note": "先按自测等级选起点，再按周计划训练。",
        "hero_stat": str(len(exercises)) if exercises else "",
        "hero_stat_label": "动作",
        "hero_frame": max(0.0, min(frame_times.values()) - 5.0) if frame_times else None,
        "badges": badges,
        "exercises": exercises,
        "tips": tips,
        "tips_title": "执行要点",
        "warn": warn,
        "plan": plan,
        "plan_title": "本周安排",
        "levels": levels,
        "levels_title": "自测等级",
        "source_lines": source_lines,
    }
