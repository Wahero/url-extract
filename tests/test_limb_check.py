"""训练卡截图的肢体部位判定与覆盖检查（limb_check）单元测试。"""

from url_extract.limb_check import (
    audit_card_images,
    check_limb_coverage,
    classify_exercise_part,
)


def test_classify_lower_limb_keywords():
    assert classify_exercise_part({'name': '坐姿踮脚'}) == 'lower'
    assert classify_exercise_part({'name': '抗阻髋外展', 'goal': '强化臀中肌'}) == 'lower'
    assert classify_exercise_part({'name': 'KNEE EXTENSION'}) == 'lower'


def test_classify_upper_limb_keywords():
    assert classify_exercise_part({'name': '肩关节绕环'}) == 'upper'
    assert classify_exercise_part({'name': '开肩开胸'}) == 'upper'


def test_classify_full_body():
    assert classify_exercise_part({'name': '深蹲'}) == 'full'
    assert classify_exercise_part({'name': '死硬拉', 'goal': ''}) == 'full'


def test_explicit_part_wins():
    assert classify_exercise_part({'name': '踮脚', 'part': 'upper'}) == 'upper'


def test_unknown_defaults_to_full():
    assert classify_exercise_part({'name': '某动作'}) == 'full'


def test_lower_crop_must_reach_bottom():
    issues = check_limb_coverage('lower', [0, 0.4, 1, 0.45], (320, 568))
    assert issues and '脚/踝' in issues[0]


def test_lower_crop_ok():
    assert check_limb_coverage('lower', [0, 0.528, 1, 0.423], (320, 568)) == []


def test_short_crop_flagged():
    issues = check_limb_coverage('lower', [0, 0.8, 1, 0.15], (320, 568))
    assert any('高度' in i for i in issues)


def test_upper_crop_must_include_head():
    issues = check_limb_coverage('upper', [0, 0.4, 1, 0.5], (320, 568))
    assert issues and '头/肩' in issues[0]


def test_upper_crop_ok():
    assert check_limb_coverage('upper', [0, 0.0, 1, 0.6], (320, 568)) == []


def test_no_crop_passes():
    assert check_limb_coverage('lower', None, (320, 568)) == []


def test_audit_card_images_report_shape():
    report = audit_card_images([
        {'name': '坐姿提膝', 'src_crop': [0, 0.528, 1, 0.423]},
        {'name': '肩推', 'part': 'upper', 'src_crop': [0, 0.5, 1, 0.4]},
    ])
    assert len(report) == 2
    assert report[0]['part'] == 'lower' and report[0]['issues'] == []
    assert report[1]['part'] == 'upper' and report[1]['issues']