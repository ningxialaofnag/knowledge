#!/usr/bin/env python3
"""writing_v2.pack — 步骤6：最终输出打包（4 件交付物）。

用户要的是「能直接拿去用」的一包东西，不是一段聊天文字：
  ① 定稿文稿（docx，走仓库既有排版 kit）
  ② 合规差异核查表（xlsx，五列固定）
  ③ 待人工确认疑点清单（md）
  ④ 本次素材索引清单（md，区分内部/行业标准/学术文献）

文件落在 exports/writing_v2/<run_id>/ 下，路径写进运行记录，前端直接给下载链接。
"""
from __future__ import annotations

import json
import os
import re
import time

import config

RUN_ROOT = os.path.join(config.DATA_DIR, 'writing_v2', 'runs')
OUT_ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                       '..', 'exports', 'writing_v2'))
FIELDS = ['原文片段', '规范原文', '不符合点', '修改建议', '来源库']


def _safe(name: str, fallback: str = '文稿') -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', '_', (name or '').strip())
    return (s[:40] or fallback)


_LEAD_RE = re.compile(
    r'^(好|嗯|那么|那|行|可以|ok|OK|请你?|麻烦你?|你现在|根据|按照|依据|基于|结合|参考|'
    r'用|拿|聊天记录|对话记录|通话记录|聊天|记录|素材|材料|资料|文档|文件|'
    r'帮我|帮|生成|撰写|起草|写|做|出|拟|整理|汇总|一份|一个|一篇|个|份)')


def _title_of(spec: dict) -> str:
    """从任务原话里取出一个像标题的短语，别把聊天口语当文稿标题。

    2026-12-08 实测：用户说「好，那你现在根据我和豆包的近几天的通话记录。聊天记录，
    帮我生成一个知识中枢的升级改造方案。」，交付的 Word 首页标题就是这一整句口语——
    连「好，那你现在」都印在标题上，不像稿子，像聊天记录截图。

    做法：按分句/逗号切成小段，从前往后逐段丢弃「应声词、依据从句、请求动词」这类
    引子（丢弃条件是：这一段以这些词开头，且丢掉之后还剩 ≥8 个字），直到剩下的主语
    部分稳定；再删「的」，得到「知识中枢升级改造方案」这种短语。剥完太短才回落体裁名。
    """
    raw = (spec.get('task_text') or '').strip()
    genre = (spec.get('genre') or '文稿').strip()

    # 1) 先按句号/分号/逗号切段，逐段剥引子
    segs = [x for x in re.split(r'[。；;，,]', raw) if x.strip()]
    while len(segs) > 1 and _LEAD_RE.match(segs[0].strip()):
        rest = '，'.join(x.strip() for x in segs[1:])
        if len(re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', rest)) < 8:
            break
        segs = segs[1:]
    t = segs[0].strip() if segs else ''
    # 2) 段内再剥：应声词 → 称呼/请求 → 动词 → 数量词，剥到不再变化
    for _ in range(5):
        before = t
        t = re.sub(r'^(那|那么|嗯|好|行|可以)[\s，,、]*', '', t)
        t = re.sub(r'^(请您?|麻烦您?|你|您)(现在)?(给我)?', '', t)
        t = re.sub(r'^(现在)?(帮我|帮)?', '', t)
        t = re.sub(r'^(生成|撰写|起草|写|做|出|拟|整理|汇总)', '', t)
        t = re.sub(r'^(一份|一个|一篇|个|份)', '', t)
        t = re.sub(r'^[\s，,、。；;：:]+', '', t)
        if t == before:
            break
    t = re.sub(r'[，。；;、\s]+$', '', t).replace('的', '')
    if t.startswith('我') and len(t) > 8:
        t = t[1:]
    if len(t) < 6:
        return genre
    t = t[:40]
    if genre and genre not in t and len(t) < 24 and not t.endswith('方案'):
        t = t + genre
    return t


def _into(path: str, out_dir: str, want_name: str) -> str:
    """把生成器写到 exports/ 的文件挪进本次运行目录。

    doc_write/xlsx_write 内部的 _safe() 会把传进去的整个路径里的斜杠都换成下划线，
    于是文件跑到 exports/ 根下、名字变成一长串路径拼接（实测：
    「…writing_v2_.._exports_writing_v2_20261206__20261206_131821.xlsx」）。
    所以这里只传文件名，生成后再挪进 run 目录。
    """
    if not path or not os.path.exists(path):
        return path or ''
    target = os.path.join(out_dir, want_name + os.path.splitext(path)[1])
    if os.path.abspath(path) == os.path.abspath(target):
        return target
    try:
        import shutil
        os.makedirs(out_dir, exist_ok=True)
        shutil.move(path, target)
        return target
    except Exception:  # noqa: BLE001 挪不动就留在原地，至少不丢文件
        return path


def _docx(spec, sections, title, out_dir) -> str:
    try:
        from tools.doc_write import doc_write
        out = doc_write(title=title, sections=sections or [{'heading': '',
                                                            'paragraphs': ['（无内容）']}],
                        author='', toc=False, cover=False,
                        filename=_safe(title) + '_定稿.docx')
        # doc_write 返回的是一段中文摘要（「已生成 Word 文档：/path/…docx」），
        # 不是路径本身——上个版本直接把它当路径返回，测试里 os.path.exists 直接挂。
        m = re.search(r'(/[^\s：]+\.docx)', out or '')
        if m and os.path.exists(m.group(1)):
            return _into(m.group(1), out_dir, _safe(title) + '_定稿')
        return out if isinstance(out, str) else ''
    except Exception as e:  # noqa: BLE001 docx 失败不能让交付停摆
        import rag_utils as ru
        ru.log.warning('定稿 docx 生成失败: %s', e)
        # 退到纯 md，保证内容不丢
        p = os.path.join(out_dir, _safe(title) + '_定稿.md')
        with open(p, 'w', encoding='utf-8') as f:
            f.write('# %s\n\n' % title)
            for s in sections or []:
                f.write('## %s\n\n' % (s.get('heading') or ''))
                for para in s.get('paragraphs') or []:
                    f.write(para + '\n\n')
        return p


def _xlsx(audit_result, out_dir) -> str:
    rows = [[i] + [r.get(k) or '' for k in FIELDS] + [r.get('严重程度') or '']
            for i, r in enumerate(audit_result.get('rows') or [], 1)]
    if not rows:
        rows = [['1', '（无差异）', '—', '未发现不符合项', '—', '—', '—']]
    try:
        from tools.xlsx_write import xlsx_write
        out = xlsx_write([{'name': '合规差异核查表',
                           'columns': ['序号'] + FIELDS + ['严重程度'],
                           'rows': rows,
                           'title': '合规差异核查表（本次流水线自动生成）'}],
                         filename='合规差异核查表')
        m = re.search(r'(/[^\s：]+\.xlsx)', out or '')
        return _into(m.group(1), out_dir, '合规差异核查表') if m else out
    except Exception as e:  # noqa: BLE001
        import rag_utils as ru
        ru.log.warning('核查表 xlsx 生成失败: %s', e)
        p = os.path.join(out_dir, '合规差异核查表.csv')
        with open(p, 'w', encoding='utf-8-sig') as f:
            f.write(','.join(['序号'] + FIELDS + ['严重程度']) + '\n')
            for r in rows:
                f.write(','.join('"%s"' % str(x).replace('"', "'") for x in r) + '\n')
        return p


def _pending_md(spec, draft_res, audit_result, revise_res, materials, out_dir) -> str:
    lines = ['# 待人工确认疑点清单', '',
             '- 任务：%s' % (spec.get('task_text') or ''),
             '- 类型：%s ｜ 体裁：%s' % (spec.get('task_type'), spec.get('genre')),
             '- 核查结论：%s 条差异，合规得分 %s' % (len(audit_result.get('rows') or []),
                                             audit_result.get('score')),
             # 两件事别混成一个数：核查表查的是「与规范不符」，
             # 下面列的是「正文里没有素材依据、已加标记的句子」。
             '- 无依据标记：%s 处（句后已标，需你判断留不留）'
             % len(draft_res.get('unsupported') or []), '']
    n = 0
    for u in draft_res.get('unsupported') or []:
        n += 1
        lines.append('%d. **无检索依据**：%s  \n   - 原因：%s' % (n, u.get('sentence', '')[:160],
                                                         u.get('reason', '')))
    for r in draft_res.get('gate_failed') or []:
        n += 1
        lines.append('%d. **起草门禁未过**：%s  \n   - 处理：已照常出稿，请在定稿里补足该项'
                     % (n, str(r)[:160]))
    for s in revise_res.get('skipped') or []:
        n += 1
        lines.append('%d. **核查表第 %s 条未能自动改**：%s  \n   - 原因：%s'
                     % (n, s.get('row'), (s.get('frag') or '')[:120], s.get('reason')))
    if draft_res.get('missing_sections'):
        n += 1
        lines.append('%d. **漏写章节已补占位**：%s（内容待补）'
                     % (n, '、'.join(draft_res['missing_sections'])))
    if not n:
        lines.append('本轮未发现需要人工确认的疑点（仍建议通读一遍）。')
    p = os.path.join(out_dir, '待人工确认疑点清单.md')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return p


def _materials_md(materials, route_res, out_dir, spec=None) -> str:
    groups = {'内部私有库': [], '行业标准库': [], '学术文献库': []}
    for m in materials:
        groups.setdefault(m.get('lib'), []).append(m)
    lines = ['# 本次素材索引清单', '',
             '- 启用/命中库：%s' % ('、'.join(route_res.get('libs_used') or ['无'])),
             '- 被关闭的库：%s' % ('、'.join(route_res.get('libs_disabled') or ['无']))]
    # 用户指定了时间范围就把账算清楚：区间内几条、区间外补了几条、剔掉几条
    win = (spec or {}).get('time_window') or {}
    if win:
        lines.append('- 时间范围：%s' % (win.get('label') or ''))
        if win.get('mode') == 'conv':
            lines.append('- 取料方式：只从「%s」按日期取，区间内共 %s 块 / %s 个文档，'
                         '本次取样 %s 条进稿；未使用区间外素材'
                         % (win.get('source') or '对话记录', win.get('available', 0),
                            win.get('docs', 0), win.get('kept', 0)))
            for d in (win.get('days') or []):
                lines.append('- 命中：%s · %s 块%s'
                             % (d.get('date'), d.get('chunks'),
                                ('（%s–%s）' % (d.get('first'), d.get('last')))
                                if d.get('first') and d.get('last') and
                                d.get('first') != d.get('last') else ''))
            if win.get('fallback'):
                lines.append('- 注意：该来源在区间内没有记录，已退回最近日期 %s 条（标「区间外」）'
                             % win.get('topped_up', 0))
        else:
            lines.append('- 区间内命中 %s 条；区间外补足 %s 条（清单里标「区间外」）；剔除 %s 条'
                         % (win.get('kept', 0), win.get('topped_up', 0), win.get('dropped', 0)))
            if win.get('fallback'):
                lines.append('- 注意：指定区间内一条素材都没命中，已退回全库检索，结论请人工确认')
    lines.append('')
    for lib, items in groups.items():
        lines.append('## %s（%d 条）' % (lib, len(items)))
        if not items:
            lines.append('（本次未取到素材）')
            lines.append('')
            continue
        for i, m in enumerate(items, 1):
            lines.append('%d. 《%s》%s%s  \n   - 来源：%s%s  \n   - 摘要：%s'
                         % (i, m.get('title') or '（未命名）',
                            (' 标准号：%s' % m['std_no']) if m.get('std_no') else '',
                            '（区间外）' if m.get('out_of_window') else '',
                            m.get('source') or '（内部库）', m.get('anchor') or '',
                            (m.get('excerpt') or (m.get('text') or '')[:100]).replace('\n', ' ')))
        lines.append('')
    if route_res.get('conflicts'):
        lines += ['## 内部与外部口径冲突（已按内部为准）', '']
        for c in route_res['conflicts']:
            lines.append('- 标准号 %s：内部「%s」／外部「%s」'
                         % (c.get('std_no') or '—',
                            ((c.get('internal') or {}).get('text') or '')[:80],
                            (c.get('external') or {}).get('title') or ''))
    p = os.path.join(out_dir, '素材索引清单.md')
    with open(p, 'w', encoding='utf-8') as f:
        f.write('\n'.join(lines) + '\n')
    return p


def pack(run_id: str, spec: dict, route_res: dict, draft_res: dict,
         audit_result: dict, revise_res: dict, out_dir: str | None = None) -> dict:
    """步骤6。返回 4 个交付物路径 + 运行记录路径。"""
    materials = route_res.get('materials') or []
    out_dir = out_dir or os.path.join(OUT_ROOT, run_id)
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(RUN_ROOT, exist_ok=True)
    title = _title_of(spec)

    sections = draft_res.get('sections') or []
    # 定稿用修订后的正文；章节结构按修订文本重新解析，保证一致
    if revise_res.get('text'):
        sections = draft_res.get('sections') or []
        from writing_v2.draft import _parse_sections
        sections = _parse_sections(revise_res['text'])

    docx_path = _docx(spec, sections, title, out_dir)
    audit_xlsx = _xlsx(audit_result, out_dir)
    pending_md = _pending_md(spec, draft_res, audit_result, revise_res, materials, out_dir)
    materials_md = _materials_md(materials, route_res, out_dir, spec)

    record = {
        'run_id': run_id, 'created': time.strftime('%Y-%m-%d %H:%M:%S'),
        'title': title, 'spec': spec,
        'outputs': {'docx': docx_path, 'audit_xlsx': audit_xlsx,
                    'pending_md': pending_md, 'materials_md': materials_md,
                    'dir': os.path.abspath(out_dir)},
        'audit': {'score': audit_result.get('score'),
                  'rows': len(audit_result.get('rows') or []),
                  'by_lib': audit_result.get('by_lib') or {}},
        'revise': {'applied': revise_res.get('applied'),
                   'skipped': len(revise_res.get('skipped') or [])},
        'materials': [{'lib': m.get('lib'), 'title': m.get('title'),
                       'source': m.get('source'), 'anchor': m.get('anchor'),
                       'std_no': m.get('std_no')} for m in materials],
        'libs_used': route_res.get('libs_used') or [],
        'conflicts': route_res.get('conflicts') or [],
    }
    run_json = os.path.join(RUN_ROOT, '%s.json' % run_id)
    with open(run_json, 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    record['run_json'] = run_json
    return record
