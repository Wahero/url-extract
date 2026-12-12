"""Structured digest -> training-card content conversion tests."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from url_extract.card_content import build_card_content  # noqa: E402

FIXTURES = Path(__file__).parent / "fixtures"


def _load(name: str) -> dict:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def test_sports_digest_builds_card_content():
    content = build_card_content(_load("bilibili_sports_isometrics.json"))
    assert content["title"] == "瘦子真正应该练的，不是增肌，"
    assert content["title_accent"] == "而是这种力量"
    assert len(content["exercises"]) == 6
    assert [p["day"] for p in content["plan"]] == ["周一", "周二", "周三", "周四", "周五"]
    assert len(content["levels"]) == 4
    assert content["tips"]
    assert content["badges"]
    assert content["source_lines"]


def test_sports_exercise_doses_are_combined():
    content = build_card_content(_load("bilibili_sports_isometrics.json"))
    by_name = {ex["name"]: ex for ex in content["exercises"]}
    assert "×" in by_name["深度分腿蹲"]["dose"]
    assert "20~30秒" in by_name["深度分腿蹲"]["dose"]
    assert "×" in by_name["靠墙倒立"]["dose"]
    assert by_name["克服式等长训练"]["dose"] == "3~5秒"
    assert "五次" in by_name["克服式等长训练"]["dose_note"]


def test_tutorial_digest_has_no_action_card():
    content = build_card_content(_load("bilibili_tutorial_agents.json"))
    assert content["exercises"] == []
    assert content["title"]
    assert content["source_lines"]


def test_auto_card_uses_subtitle_times_for_frames():
    data = _load("bilibili_sports_isometrics.json")
    cues = [
        ("21.0s", "第一个保持动作"),
        ("22.0s", "俯卧撑最低点"),
        ("67.0s", "深度分腿蹲"),
        ("109.0s", "这叫克服式等长训练"),
        ("148.0s", "空心体保持仰卧"),
        ("191.0s", "靠墙倒立"),
        ("233.0s", "L字支撑"),
    ]
    data["subtitle"]["items"] = [{"from": t, "content": text} for t, text in cues]
    content = build_card_content(data)
    by_name = {ex["name"]: ex for ex in content["exercises"]}
    assert by_name["俯卧撑最低点"]["frame"] == 24.5
    assert by_name["深度分腿蹲"]["frame"] == 69.5
    assert by_name["克服式等长训练"]["frame"] == 111.5
    assert content["hero_frame"] == 19.5
