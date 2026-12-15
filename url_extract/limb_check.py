"""训练卡截图的肢体部位判定与覆盖检查"""

LOWER_PART_WORDS = (
    '腿', '膝', '髋', '臀', '足', '踝', '脚', '小腿', '大腿', '腘绳', '股四头', '内收', '外展',
    '提膝', '勾腿', '踮脚', '深蹲', '弓步', '蹲', '臀桥', '硬拉', '箭步', '后踢', '抬腿', '屈髋',
    'leg', 'knee', 'hip', 'glute', 'ankle', 'calf', 'squat', 'lunge', 'curl', 'raise', 'hinge',
)
UPPER_PART_WORDS = (
    '肩', '臂', '手', '肘', '腕', '胸', '背', '颈', '头', '腰', '核心', '腹', '俯卧撑', '引体',
    '卧推', '推举', '划船', '扩胸', '绕环', '旋转', '肩胛',
    'shoulder', 'arm', 'elbow', 'wrist', 'chest', 'back', 'neck', 'head', 'push', 'row', 'press',
)
FULL_PART_WORDS = ('深蹲', '硬拉', '弓步', '箭步', 'squat', 'deadlift', 'lunge')


def classify_exercise_part(exercise) -> str:
    """判定动作主要部位：'upper' / 'lower' / 'full'。

    显式 ex['part'] 优先；否则看动作名 + 目标里的关键词。
    """
    ex = exercise or {}
    explicit = str(ex.get('part', '') or '').strip().lower()
    if explicit in ('upper', 'lower', 'full'):
        return explicit
    hay = ' '.join(str(ex.get(k, '') or '') for k in ('name', 'en', 'goal')).lower()
    if any(w.lower() in hay for w in FULL_PART_WORDS):
        return 'full'
    if any(w.lower() in hay for w in LOWER_PART_WORDS):
        return 'lower'
    if any(w.lower() in hay for w in UPPER_PART_WORDS):
        return 'upper'
    return 'full'


def check_limb_coverage(part, crop, src_size=None, subject_box=None) -> list:
    """检查裁切是否完整展示目标部位，返回问题列表（空列表 = 通过）。

    crop:         归一化 [x, y, w, h]（原帧坐标）；None / 空 = 未裁切 = 全幅。
    src_size:     (w, h) 原帧尺寸。
    subject_box:  归一化 [x, y, w, h]，主体（人）在原帧里的位置；
                 给了它就按「主体是否被完整框住」判定，比按画面绝对位置准。
    """
    issues = []
    part = (part or 'full').lower()
    if not crop:
        return issues
    try:
        x, y, cw, ch = (float(v) for v in crop)
    except (TypeError, ValueError):
        return ['裁切参数无法解析：%r' % (crop,)]
    bottom = y + ch
    top = y

    if subject_box:
        try:
            sx, sy, sw, sh = (float(v) for v in subject_box)
        except (TypeError, ValueError):
            sx, sy, sw, sh = 0.0, 0.0, 1.0, 1.0
        subj_top, subj_bot = sy, sy + sh
        overlap = max(0.0, min(bottom, subj_bot) - max(top, subj_top))
        covered = overlap / sh if sh > 0 else 1.0
        if covered < 0.90:
            issues.append('裁切只框住主体 %.0f%%，动作部位显示不全（需 ≥90%%）' % (covered * 100))
        if part in ('lower', 'full') and bottom < subj_bot - 0.03:
            issues.append('裁切底部未覆盖到主体脚/踝（主体底边 %.0f%%，裁切底边 %.0f%%）'
                           % (subj_bot * 100, bottom * 100))
        if part in ('upper', 'full') and top > subj_top + 0.03:
            issues.append('裁切起点未包含主体头/肩（主体顶边 %.0f%%，裁切顶边 %.0f%%）'
                           % (subj_top * 100, top * 100))
        return issues

    if part in ('lower', 'full'):
        if bottom < 0.90:
            issues.append('下肢动作：裁切底部只到画面 %.0f%%，脚/踝可能被切掉（需 >=90%%）' % (bottom * 100))
        if ch < 0.30:
            issues.append('下肢动作：裁切高度仅 %.0f%%，腿部可能显示不全（需 >=30%%）' % (ch * 100))
    if part in ('upper', 'full'):
        if top > 0.25:
            issues.append('上肢动作：裁切起点在画面 %.0f%%，头/肩可能被切掉（需 <=25%%）' % (top * 100))
        if ch < 0.30:
            issues.append('上肢动作：裁切高度仅 %.0f%%，上半身可能显示不全（需 >=30%%）' % (ch * 100))
    return issues


def audit_card_images(exercises, src_size=None) -> list:
    """批量检查一组动作的截图覆盖情况。

    返回 [{'index','name','part','crop','subject_box','issues'}]，issues 为空表示通过。
    """
    report = []
    for idx, ex in enumerate(exercises or [], 1):
        ex = ex or {}
        part = classify_exercise_part(ex)
        crop = ex.get('src_crop')
        subject_box = ex.get('subject_box')
        report.append({
            'index': idx,
            'name': ex.get('name', ''),
            'part': part,
            'crop': crop,
            'subject_box': subject_box,
            'issues': check_limb_coverage(part, crop, src_size, subject_box),
        })
    return report