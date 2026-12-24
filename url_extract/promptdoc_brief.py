# 提示词文档的人读模式（brief）：标题 + 一行提示词，可直接复制。

import re

try:
    from .promptdoc import KIND_LABELS
except ImportError:  # 直接以文件方式加载时
    KIND_LABELS = {
        'explicit_quote': '原文明确标注为提示词',
        'quoted_instruction': '引号／引用块内的指令模板',
        'imperative_line': '独立成段的祈使句',
        'weak_mention': '仅含提示词相关关键词',
    }

MAX_LINE = 190


def condense_one_line(text, limit=MAX_LINE):
    # 把一段提示词压成一行：取首句，超长按长度截断并补省略号
    t = ' '.join((text or '').split())
    if not t:
        return ''
    for sep in ('。', '；', '; ', '！', '!', '\n'):
        idx = t.find(sep)
        if 8 <= idx <= limit:
            return t[:idx].strip()
    if len(t) > limit:
        return t[:limit].rstrip() + '…'
    return t


def render_prompt_doc_brief(meta, confirmed, pending, lang='zh'):
    # 人读版提示词文档：每条提示词压成一行，适合直接复制使用
    meta = meta or {}
    title = meta.get('title', '') or '提示词集'
    out = []
    a = out.append
    a('# %s · 提示词清单' % title)
    a('')
    a('> 这是「**提示词生成提示词文档**：下面每条标题下的一句话，就是一条可以直接复制使用的提示词。')
    a('> 用法：挑一条 → 复制 → 把 `{占位符}` 换成你的变量 → 粘进 AI 编程工具 → 按顺序往下做，每条验收通过再进下一条。')
    a('>')
    if meta.get('url'):
        a('> 来源：%s ｜ 原链接：%s' % (meta.get('source_label', '原内容'), meta['url']))
    else:
        a('> 来源：%s' % meta.get('source_label', '原内容'))
    if meta.get('extract_method'):
        a('> 抽取方式：%s' % meta['extract_method'])
    if meta.get('extracted_at'):
        a('> 抽取时间：%s' % meta['extracted_at'])
    a('')
    a('## 怎么用')
    a('')
    a('1. 先准备一张你喜欢的参考图（有的提示词里会写「参考设定图」）。')
    a('2. 从 **01** 开始，一条一条往下做；每条做完在本地预览里验收通过，再进下一条。')
    a('3. 想跳段就按标题挑：只想改单品看 02，画面发灰发假先 05 再 07，想让场景活起来看 08。')
    a('')
    a('## 提示词（每条一行，直接复制）')
    a('')
    if not confirmed:
        a('_未发现明确可用的提示词。_')
        a('')
    for i, c in enumerate(confirmed, 1):
        head = (c.get('title') or c.get('text', '')[:24] or '').strip().replace('\n', ' ')
        a('**%02d · %s**' % (i, head or '未命名'))
        a(c.get('brief') or condense_one_line(c.get('text', '')))
        a('')
    variants = meta.get('variants') or []
    if variants:
        a('## 可以替换的视觉方案')
        a('')
        a('把下面任意一条填进提示词里的 `{视觉方案}` 位置，整体气质就跟着变：')
        a('')
        for v in variants:
            a('- %s' % v)
        a('')
    a('## 待确认（%d 条 · 需要你确认是否算提示词）' % len(pending))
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
        a('_没有待确认条目。_')
        a('')
    a('## 说明')
    a('')
    for line in (meta.get('notes') or []):
        a('- %s' % line)
    for sl in (meta.get('source_lines') or []):
        a('- %s' % sl)
    a('- 提示词由规则判定与人工确认整理，**未必是原内容的原话**，请以原文为准；仅供个人学习与私人参考，不可商用、不得转载。')
    a('')
    a('---')
    a('')
    a('> 本文档由 url-extract v%s（学术测试版）生成。' % meta.get('version', ''))
    a('')
    return '\n'.join(out)