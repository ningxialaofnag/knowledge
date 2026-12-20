# 由 scripts/extract_kb_core.py 从 rag-stack/tools/long_doc.py 抽出；不要直接改，改脚本后重跑。
#!/usr/bin/env python3
"""tools/long_doc.py — 长文档生成工具（对 agent/workflows/long_doc 的封装）。

单独一个工具而不是让模型自己分章调用，是为了：
  - 大纲、章节、合并一次成型，中间不来回丢上下文
  - 每章都带同一批知识库证据，全文口径一致
  - 生成过程能上报进度，用户知道现在写到第几章
"""
from __future__ import annotations

from kb_core.tools.registry import PERM_WRITE, ToolError, tool


@tool(
    name='doc_long_write',
    description=(
        '生成长篇正式文档（方案、报告、标准、标书等，几千到上万字）。'
        '内部流程：检索知识库素材 → 规划大纲 → 逐章撰写 → 合并排版成 docx。'
        '适合「写一份 XX 方案」「出一份 30 页的汇报材料」这类需求。'
        '用法有两种：\n'
        '  A. 直接写：topic 说清要写什么，其余交给工具。\n'
        '  B. 先看大纲再写：outline_only=true 先拿大纲给用户确认，'
        '用户同意后把大纲的 sections 作为 outline 传回来写正文。\n'
        '短文档（一两页）用 doc_write 更快。指定文稿类型时传 template：'
        'fangan（方案）/ zhidu（管理制度）/ guifan（技术规范）/ biaozhun（管理标准）/'
        ' zhaobiao（招标文件，采购方出）/ biaoshu（投标文件，投标方写）/'
        ' gongwen（公文）/ baogao（报告）。'
    ),
    parameters={
        'type': 'object',
        'properties': {
            'topic': {'type': 'string', 'description': '要写什么：主题 + 背景 + 特殊要求，尽量说全'},
            'template': {'type': 'string', 'description': '文稿类型模板，可省略：fangan/zhidu/guifan/biaozhun/zhaobiao/biaoshu/gongwen/baogao'},
            'title': {'type': 'string', 'description': '指定标题，省略则由模型拟定', 'default': ''},
            'subtitle': {'type': 'string', 'description': '封面副标题（如招标编号、文号），可省略', 'default': ''},
            'target_words': {'type': 'integer', 'description': '目标字数，默认 6000', 'default': 6000},
            'outline_only': {'type': 'boolean', 'description': 'true=只出大纲不写正文', 'default': False},
            'need_only': {
                'type': 'boolean',
                'description': 'true=先不写正文，只回一张「我理解你要的是……」的需求确认单'
                               '（文种、对象、受众、你提的硬要求逐条、我按惯例补的假设、'
                               '需要你定的问题）。用户需求只有一两句话、或可能是投标方'
                               '却说要招标文件这种方向风险时，先用它让用户核对一眼，'
                               '确认后再调用一次并传 need_spec。',
                'default': False,
            },
            'need_spec': {
                'type': 'object',
                'description': '已确认的需求规格书：need_only 返回的那个 spec 对象，'
                               '用户改过哪条就改哪条再传回来，跳过重新解析。',
            },
            'rewrite_sections': {
                'type': 'array',
                'items': {'type': 'string'},
                'description': '只重写这几章（按章节标题），其余章节复用已落盘的稿件；'
                               '如「第三章再硬一点」就传 ["第三章 评标办法"]',
            },
            'fresh': {'type': 'boolean',
                      'description': 'true=忽略已落盘稿件，整篇重写（默认 false 时会复用）',
                      'default': False},
            'outline': {
                'type': 'array',
                'description': '已确认的大纲，每项 {heading, level, brief}；给了就不再自动规划',
                'items': {
                    'type': 'object',
                    'properties': {
                        'heading': {'type': 'string'},
                        'level': {'type': 'integer'},
                        'brief': {'type': 'string'},
                        'words': {'type': 'integer'},
                        'need_table': {'type': 'boolean'},
                        'table_hint': {'type': 'string'},
                    },
                    'required': ['heading'],
                },
            },
            'author': {'type': 'string', 'description': '落款单位', 'default': ''},
            'date_text': {'type': 'string', 'description': '成文日期', 'default': ''},
            'style': {'type': 'string', 'description': '版式 default/gongwen/bid，省略跟随模板', 'default': ''},
            'filename': {'type': 'string', 'description': '文件名', 'default': ''},
        },
        'required': ['topic'],
    },
    permission=PERM_WRITE,
    timeout=1800,
)
def doc_long_write(topic: str, template: str = '', title: str = '',
                   subtitle: str = '', target_words: int = 6000,
                   outline_only: bool = False,
                   outline: list | None = None, author: str = '',
                   rewrite_sections: list | None = None, fresh: bool = False,
                   date_text: str = '', style: str = '',
                   filename: str = '', need_only: bool = False,
                   need_spec: dict | None = None) -> str:
    from kb_core.workflows import long_doc

    topic = (topic or '').strip()
    if not topic:
        raise ToolError('请说明要写什么主题')

    res = long_doc.generate(
        topic,
        template_id=(template or '').strip() or None,
        outline=outline,
        title=title,
        subtitle=subtitle,
        target_words=max(800, min(int(target_words or 6000), 30000)),
        author=author,
        date_text=date_text,
        style=(style or '').strip() or None,
        filename=filename,
        outline_only=bool(outline_only),
        rewrite_sections=rewrite_sections,
        fresh=bool(fresh),
        spec=need_spec or None,
        need_only=bool(need_only),
    )

    if need_only:
        return res.get('report') or ''

    if res.get('outline') and outline_only:
        plan = res['outline']
        lines = [f'拟定标题：{plan["title"]}']
        if plan.get('subtitle'):
            lines.append(f'副标题：{plan["subtitle"]}')
        lines.append(f'已检索素材 {res.get("evidence_count", 0)} 条')
        lines.append('')
        lines.append('章节大纲：')
        for i, s in enumerate(plan['sections'], 1):
            indent = '  ' * (max(1, int(s.get('level') or 1)) - 1)
            brief = f' — {s["brief"]}' if s.get('brief') else ''
            tail = ''
            if s.get('words'):
                tail += f'（约 {s["words"]} 字）'
            if s.get('need_table'):
                tail += '［需表格］' + (f' {s["table_hint"]}' if s.get('table_hint') else '')
            lines.append(f'{indent}{s["heading"]}{brief}{tail}')
        lines.append('')
        lines.append('确认后调用 doc_long_write，把上面的 sections 作为 outline 传回来即可写正文。')
        return '\n'.join(lines)

    return res.get('report') or '文档已生成'
