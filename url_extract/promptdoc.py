"""提示词提取与「提示词生成提示词」文档渲染。

用途：从视频字幕 / 文章正文里找出可复用的提示词（prompt），整理成一份独立 Markdown 文档——
这份文档本身是**用来生成提示词的提示词文档**：读者照着模板填空，就能再产出同类内容。

判定分三档（由强到弱）：
  explicit_quote    明确写了「提示词 / prompt / 复制这段」→ 直接采信
  quoted_instruction 引号内的祈使句 → 采信
  imperative_line   独立成段的祈使句 → 采信
  weak_mention     只提到「风格 / 镜头 / 提示」等关键词 → 存疑，交用户确认

拿不准的一律进 pending，由 agent 在交付前用 ask_user 让用户确认（脚本不替用户决定）。
"""

import re

# 明确标注：中文标记必须带冒号/引号，英文必须带冒号，避免把散文里的 "prompt engineering" 当成提示词
EXPLICIT_RE = re.compile(
    r'(?:提示词|提示语|咒语|指令)\s*[：:「『“"]'
    r'|(?:复制这段|复制以下|粘贴这段|套用以下|照着写|按这个格式写)'
    r'|\b[pP][rR][oO][mM][pP][tT]\s*[：:]'
)

IMPERATIVE_HEADS = (
    '帮我', '请你', '请', '写一', '写个', '生成', '画一', '画个', '做一个', '做一',
    '创建', '输出', '列出', '扮演', '想象', '设计一', '给我',
    'Imagine', 'Write', 'Generate', 'Create', 'Act as', 'You are', 'Role', 'Summarize', 'Explain',
)

# 界面话术白名单：这些是 UI 控件/导航文案，不是提示词
UI_PHRASES = (
    '输出将保存在', '请在此处', '购买更多', '立即购买', '点击下载', '登录后', '关注后',
    '评论区', '点击查看', '扫码', '订阅', '保存到', '请选择', '搜索结果', '加载中',
    '更多信息', '展开全文', '查看更多', '已保存', '复制链接', '加入购物车',
)

PROMPT_TASTE_WORDS = (
    '风格', '镜头', '画面', '光线', '氛围', '色调', '质感', '构图', '细节', '风格化',
    '提示', '模板', '格式', '语气', '口吻', '人设', '画风', '运镜', '分镜',
)

MIN_LEN = 8
MAX_LEN = 600

QUOTE_RE = re.compile(r'[「『“]([^」』”]{%d,%d})[」』”]' % (MIN_LEN, MAX_LEN))
LINE_RE = re.compile(r'^[^\n]{%d,%d}$' % (MIN_LEN, 220), re.M)


def _norm(s: str) -> str:
    """归一化：去掉空白与标点/引号，用于去重比较。"""
    return re.sub(r'[\s　，。、；：？！「」『』“”‘’"\'（）()【】\[\]#*·|—\-…~]', '', s or '')


def _looks_imperative(text: str) -> bool:
    t = (text or '').strip()
    return any(t.startswith(h) or (' ' + h) in t[:24] for h in IMPERATIVE_HEADS)


def _has_taste_word(text: str) -> bool:
    return any(w in (text or '') for w in PROMPT_TASTE_WORDS)


def _split_blocks(text: str) -> list:
    """按空行切块（提示词常以整段出现）。"""
    parts = re.split(r'\n\s*\n', text or '')
    return [p.strip() for p in parts if p and p.strip()]


def _heading_before(text: str, pos: int) -> str:
    """取引用块之前最近的小标题（如「1. **P01 · 粗建模**」），用作清单条目标题。"""
    if pos <= 0:
        return ''
    head = text[:pos].rstrip().split('\n')[-4:]
    for line in reversed(head):
        s = line.strip()
        if not s:
            continue
        m = re.match(r'^(?:\d+[.)]\s*)?\*{1,2}\s*(.+?)\s*\*{1,2}\s*$', s)
        if m:
            return m.group(1).strip()
        m = re.match(r'^#{1,4}\s*(.+?)\s*$', s)
        if m:
            return m.group(1).strip()
    return ''


def detect_prompt_candidates(text: str, limit: int = 40) -> list:
    """从文本里找出提示词候选。

    返回 [{'text','kind','confidence','evidence','offset'}]，按出现顺序。
    """
    text = text or ''
    out = []
    seen = set()

    def _add(t, kind, conf, evidence, offset, title=''):
        key = _norm(t)[:120]
        if not key or key in seen:
            return
        seen.add(key)
        out.append({'text': t.strip(), 'kind': kind, 'confidence': conf,
                    'evidence': evidence, 'offset': offset, 'title': title or ''})

    # 1) 明确标注「提示词 / prompt / 复制这段」→ 采信
    for m in EXPLICIT_RE.finditer(text):
        tail = text[m.end(): m.end() + MAX_LEN]
        blocks = _split_blocks(tail)
        block = blocks[0] if blocks else tail.strip().split('\n')[0]
        block = block.lstrip('：:，,、；; ').strip()
        if len(_norm(block)) >= MIN_LEN:
            _add(block, 'explicit_quote', 0.92,
                 '原文中明确标注为提示词（%s）' % m.group(0), m.start())

    # 2) 引号内的祈使句 → 采信；仅是普通引用 → 存疑
    for m in QUOTE_RE.finditer(text):
        inner = m.group(1)
        if _looks_imperative(inner):
            _add(inner, 'quoted_instruction', 0.80, '引号内为祈使句', m.start())
        elif _has_taste_word(inner):
            _add(inner, 'weak_mention', 0.42, '引号内含风格/提示类关键词', m.start())

    # 2b) Markdown 引用块（> 开头）→ 提示词常写在引用里
    #     按「连续引用行」分组：同一节里可能连着排了多条提示词，不能并成一条
    run = []
    runs = []
    for ln in (text or '').split('\n'):
        s = ln.strip()
        if s.startswith('>'):
            run.append(s.lstrip('> ').strip())
        else:
            if run:
                runs.append(' '.join(x for x in run if x).strip())
                run = []
    if run:
        runs.append(' '.join(x for x in run if x).strip())
    for quote in runs:
        if len(_norm(quote)) < 20:
            continue
        if any(p in quote for p in UI_PHRASES):
            continue
        pos = text.find(quote[:40])
        _title = _heading_before(text, pos)
        if ':' in quote or '：' in quote or _looks_imperative(quote):
            conf = 0.80 if _looks_imperative(quote) else 0.72
            _add(quote, 'quoted_instruction', conf, 'Markdown 引用块中的指令模板', pos, title=_title)
        elif len(_norm(quote)) <= 160:
            _add(quote, 'weak_mention', 0.62, 'Markdown 引用块，缺明显指令特征', pos, title=_title)

    # 3) 独立成段的祈使句 → 采信（过滤界面话术与普通陈述句）
    for blk in _split_blocks(text):
        for line in blk.split('\n'):
            line = line.strip().lstrip('-*·• ').strip()
            if not (MIN_LEN <= len(line) <= 220):
                continue
            if any(p in line for p in UI_PHRASES):
                continue
            # 普通陈述句（以句号收尾且没有逗号/冒号）不算提示词
            if line.endswith('。') and not any(ch in line for ch in '，,：:'):
                continue
            # 过去式叙述（生成了/写了/画了）不是指令
            if re.match(r'^\s*(生成|写|画|做|输出|创建|描述|列出)[了过]', line):
                continue
            if _looks_imperative(line) and not _has_taste_word(line):
                _add(line, 'imperative_line', 0.70, '独立成段的祈使句', max(0, text.find(line)))
                break

    # 4) 只提到关键词的短句 → 存疑
    for m in LINE_RE.finditer(text):
        line = m.group(0).strip().lstrip('> ').strip()
        if EXPLICIT_RE.match(line) or re.match(r'(提示词|提示语|咒语|指令)\s*[：:]', line):
            # 开头就是「提示词 / prompt」的，交给规则 1 处理，这里不重复收
            continue
        if any(p in line for p in UI_PHRASES):
            continue
        if line.startswith(('#', '*', '|', '-', '>', chr(96))):
            continue
        if '**' in line:
            # Markdown 加粗的标题/清单项，多半是章节名而不是提示词
            continue
        if line.endswith('。'):
            # 完整的陈述句，多半是文档正文而不是提示词
            continue
        if len(_norm(line)) > 80:
            continue
        if _has_taste_word(line) and len(_norm(line)) >= 12:
            _add(line, 'weak_mention', 0.38, '含提示词相关关键词但不像完整提示词', m.start())

    # 去重：置信度高者优先；归一化后互相包含的条目只留一条
    out.sort(key=lambda x: (-float(x.get('confidence', 0)), -len(_norm(x['text'])),
                           x['offset'] if x['offset'] >= 0 else 0))
    kept = []
    for c in out:
        key = _norm(c['text'])
        if not key:
            continue
        if any(key in _norm(k['text']) for k in kept):
            continue
        kept = [k for k in kept if _norm(k['text']) not in key]
        kept.append(c)
    kept.sort(key=lambda x: x['offset'] if x['offset'] >= 0 else 0)
    out = kept[:limit]
    return out


def split_by_confidence(candidates: list, threshold: float = 0.70) -> tuple:
    """拆成（已确认, 待确认）。低于阈值的交由用户确认。"""
    confirmed, pending = [], []
    for c in candidates or []:
        if float(c.get('confidence', 0)) >= threshold:
            confirmed.append(c)
        else:
            pending.append(c)
    return confirmed, pending


KIND_LABELS = {
    'explicit_quote': '原文明确标注为提示词',
    'quoted_instruction': '引号／引用块内的指令模板',
    'imperative_line': '独立成段的祈使句',
    'weak_mention': '仅含提示词相关关键词',
}

BT = chr(96)   # 反引号
APOS = chr(39)


def _inline(text: str, limit: int = 300) -> str:
    t = (text or '').replace(BT, APOS).replace('\n', ' ')
    if len(t) <= limit:
        return BT + t + BT
    return BT + t[:limit].rstrip() + '…' + BT


def render_prompt_doc(meta: dict, confirmed: list, pending: list, lang: str = 'zh') -> str:
    """渲染「提示词生成提示词」文档。"""
    meta = meta or {}
    title = meta.get('title', '') or '提示词集'
    out = []
    a = out.append
    a('# %s · 提示词生成提示词文档' % title)
    a('')
    a('> **这是一份「提示词生成提示词」文档**：它不是内容摘要，而是把原内容里可复用的提示词抽出来、')
    a('> 按用途整理成可填空模板——照着它就能再生成同类内容。')
    a('> **用法**：挑一条模板 → 复制 → 把 `{占位符}` 换成你的变量 → 粘进 Gemini / Claude / GPT 等模型 → 得到新内容。')
    a('')
    if meta.get('url'):
        a('> 来源：%s ｜ 原链接：%s' % (meta.get('source_label', '原内容'), meta['url']))
    else:
        a('> 来源：%s' % meta.get('source_label', '原内容'))
    a('> 抽取方式：%s；判定阈值 %s' % (meta.get('extract_method', '正文/字幕文本扫描'), meta.get('threshold', '0.70')))
    if meta.get('extracted_at'):
        a('> 抽取时间：%s' % meta['extracted_at'])
    a('')
    a('---')
    a('')
    a('## 一、怎么用这份文档')
    a('')
    a('1. **选模板**：按下面的用途挑一条；同类的可以合并使用。')
    a('2. **替换占位符**：`{花括号}` 里的是变量位——主题、风格、时长、比例、语气等，换成你的具体要求。')
    a('3. **指定输出**：在末尾补一句「输出格式：…」「不要解释，只给结果」能显著提高可用率。')
    a('4. **迭代**：不满意就把结果再喂回去，要求「只改 X」。')
    a('')
    a('---')
    a('')
    a('## 二、提示词清单（已确认 %d 条）' % len(confirmed))
    a('')
    if not confirmed:
        a('_未发现明确可用的提示词。_')
        a('')
    for i, c in enumerate(confirmed, 1):
        head = (c.get('title') or c.get('text', '')[:24] or '').strip().replace('\n', ' ')
        a('### %02d · %s' % (i, head or '未命名'))
        a('')
        a('- **判定依据**：%s' % KIND_LABELS.get(c.get('kind'), c.get('kind', '')))
        a('- **原文**：%s' % _inline(c.get('text', '')))
        a('')
        a(BT + 'text')
        a(c.get('text', ''))
        a(BT)
        a('')
    a('---')
    a('')
    a('## 三、待确认（%d 条 · 需要你确认是否算提示词）' % len(pending))
    a('')
    if pending:
        a('> 这些条目**不确定是否算提示词**，先单列出来，确认后我再并入上面的清单。')
        a('')
        a('| # | 候选内容 | 判定依据 | 置信度 |')
        a('|---|---|---|---|')
        for i, c in enumerate(pending, 1):
            frag = c.get('text', '').replace('|', '／').replace('\n', ' ')[:80]
            a('| %02d | %s | %s | %.2f |' % (i, frag, KIND_LABELS.get(c.get('kind'), ''), float(c.get('confidence', 0))))
        a('')
    else:
        a('_没有存疑条目。_')
        a('')
    a('---')
    a('')
    a('## 四、来源与版权')
    a('')
    a('- 原内容版权归原作者与平台所有；本文档为个人学习与笔记用途的抽取整理，不作商业分发。')
    if meta.get('url'):
        a('- 原链接：%s' % meta['url'])
    a('')
    a('> **重要声明**：本文档由 url-extract v%s（学术测试版）生成。' % meta.get('version', ''))
    a('> 提示词由文本规则判定与抽取，**未必是原内容的原话**，请以原文为准；其中「待确认」条目需人工确认后才可视为提示词。')
    a('> 本文档仅供个人学习与私人参考使用，不可商用、不得转载。')
    a('')
    return '\n'.join(out)