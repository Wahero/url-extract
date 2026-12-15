

from url_extract.limb_check import (
    audit_card_images,
    check_limb_coverage,
    classify_exercise_part,
)


def test_subject_box_fully_covered_passes():
    # 主体在画面 52%~76%，裁切 48%~79% → 完整框住
    assert check_limb_coverage('full', [0, 0.48, 1, 0.32], (320, 570),
                                subject_box=[0, 0.52, 1, 0.24]) == []


def test_subject_box_missing_feet_flagged():
    issues = check_limb_coverage('lower', [0, 0.48, 1, 0.20], (320, 570),
                                 subject_box=[0, 0.52, 1, 0.24])
    assert issues and ('脚/踝' in issues[0] or '主体' in issues[0])


def test_subject_box_missing_head_flagged():
    issues = check_limb_coverage('upper', [0, 0.60, 1, 0.25], (320, 570),
                                 subject_box=[0, 0.52, 1, 0.24])
    assert issues and any('头/肩' in i for i in issues)


def test_subject_box_partial_coverage_flagged():
    issues = check_limb_coverage('full', [0, 0.60, 1, 0.10], (320, 570),
                                 subject_box=[0, 0.52, 1, 0.24])
    assert any('主体' in i for i in issues)


def test_audit_reports_subject_box():
    report = audit_card_images([
        {'name': '靠墙静蹲前屈', 'part': 'full',
         'src_crop': [0, 0.48, 1, 0.32], 'subject_box': [0, 0.52, 1, 0.24]},
    ])
    assert report[0]['subject_box'] == [0, 0.52, 1, 0.24]
    assert report[0]['issues'] == []