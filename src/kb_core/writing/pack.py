# 由 scripts/extract_kb_core.py 从 rag-stack/writing_v2/pack.py 抽出；不要直接改，改脚本后重跑。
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

from kb_core import config

RUN_ROOT = os.path.join(config.KB_DATA_ROOT, 'writing_v2', 'runs')
OUT_ROOT = os.path.join(config.KB_OUTPUT_ROOT, 'writing_v2')
FIELDS = ['原文片段', '规范原文', '不符合点', '修改建议', '来源库']


def _safe(name: str, fallback: str = '文稿') -> str:
    s = re.sub(r'[\\/:*?"<>|\s]+', '_', (name or '').strip())
    return (s[:40] or fallback)


# 公文文种：标题里「关于……的通报/通知」的「的」是规范用法，不能删；
# 方案/报告这类工作文稿删掉「的」更像标题。两套规矩分开。
_GW_GENRES = {'通知', '请示', '批复', '函', '意见', '会议纪要', '纪要', '决议', '决定',
              '公告', '通告', '议案', '报告', '审查意见', '立项建议书', '审查报告'}
_SKIP_GENRE = {'', '其他', '文稿', '通用', '未知', '未定'}
_END_WORDS = ('通知', '请示', '批复', '函', '意见', '纪要', '决议', '决定', '公告', '通告',
              '议案', '报告', '方案', '建议书', '说明', '总结', '计划', '大纲', '开篇', '开头',
              '要点', '清单', '台账')

_FILL = (r'(?:嗯|啊|呃|哎|哦|那个|这个|就是|好吧|好|行|可以|ok|OK|那么|那|然后|接着|'
         r'接下来|另外|此外|同时|并且|并|以及|还有|再|顺便|现在|先|就|要|需要|得|'
         r'请你|请|麻烦你|麻烦|你|您)')
_VERB = (r'(?:帮我|帮我们|帮|给我|帮忙)?(?:生成|撰写|起草|编写|写|做|出|拟|整理|汇总|'
         r'搞|弄|制作|输出|形成|升级改造|改造|优化|改进)')
_QUAN = r'(?:一[份个篇段套张]|个|份|篇|段|套)'
_BASIS_HEAD = (r'(?:请?你?|麻烦你?)?(?:现在)?(?:要)?(?:根据|按照|依据|基于|结合|参考|'
               r'综合|用|拿|从)')
_BASIS_WORDS = r'对话|记录|聊天|通话|素材|材料|资料|文件|文档|知识库|Wiki|库'
# 光秃秃的素材名（「聊天记录」「素材」）不是标题
_MAT_WORDS = {'聊天记录', '对话记录', '通话记录', '记录', '素材', '材料', '资料',
              '文档', '文件', '内容', '聊天'}


def _clean_ask(t: str) -> str:
    """剥掉「好，那你现在帮我写一份」这类引子，只留正文主体。"""
    for _ in range(8):
        before = t
        t = re.sub(r'^[\s，,、。；;：:？！?]+', '', t)
        t = re.sub(r'^' + _FILL + r'[\s，,、]*', '', t)
        t = re.sub(r'^' + _VERB + r'[\s]*', '', t)
        t = re.sub(r'^' + _QUAN + r'[\s]*', '', t)
        if t == before:
            break
    t = re.sub(r'(这个|那个)', '', t)
    t = re.sub(r'^(怎么|如何|怎样|怎么样|能否|能不能|可不可以|是否)', '', t)
    t = re.sub(r'[，,。；;、\s：:！!？?]+$', '', t)
    t = re.sub(r'^(吧|吧，|的话)', '', t)
    return t.strip()


def _title_of(spec: dict) -> str:
    """从任务原话里取出一个像标题的短语，别把聊天口语当文稿标题。

    语音输入的请求几乎都是「引子 + 依据从句 + 请求动词 + 主体」：
      「好，那你现在根据我和豆包的近几天的通话记录。聊天记录，帮我生成一个知识中枢的升级改造方案。」
      「请你根据我和豆包近几天的对话，以及他提的一些建议以及我的一些想法，然后生成一个智能中枢。升级的一个方案。」
    期望标题是「知识中枢升级改造方案」「智能中枢升级方案」。

    2026-12-08 实测两次翻车（都是把口语整句印上 Word 首页）：
      ① 只按标点切段时，「以及他提的一些建议…」开头不是引子词，整句被当标题；
      ② 「你用这个豆包…」以「你」开头，引子词表里没有，标题 = 原话 45 字。
    所以改成：先按标点 + 连接词（以及/然后/同时…）切细，再逐句判定这一句是
    「依据从句 / 素材名 / 要求从句」还是一句「真正要的东西」，从第一句真正要的
    开始往后拼，遇到要求从句就停；最后剥引子、去指示代词、按文种决定留不留「的」。
    """
    raw = (spec.get('task_text') or '').strip()
    genre = (spec.get('genre') or '').strip()
    if not raw:
        return genre or '文稿'

    # 1) 切细：标点 + 连接词都当分隔
    parts = re.split(r'[。；;，,、\n？?！!]+|(?=以及|然后|接着|另外|此外|同时)', raw)
    segs = [p.strip() for p in parts if p and p.strip()]

    def _is_basis(c: str) -> bool:
        """依据从句：「根据/综合…对话/记录/素材」；或「他提的一些建议」这类指代内容。"""
        if re.search(r'(我|他|她|咱)(提|说|讲|给|写|发)?的?(一些)?的?'
                     r'(建议|想法|意见|看法|思路|要求)', c):
            return True
        return bool(re.match(r'^' + _BASIS_HEAD, c)) and bool(re.search(_BASIS_WORDS, c))

    def _is_demand(c: str) -> bool:
        """要求/约束从句：「重点核查…」「务必…」「并…」，不进标题。"""
        return bool(re.match(r'^(重点|主要|特别|尤其|务必|一定|请|要|需要|并将|并|同时|'
                             r'另外|以及|还有|即|具体|其余|其他|其余的都|'
                             # 「包括运行控制和经济运行」是在说内容范围，不是标题本身
                             r'包括|涵盖|分为)', c))

    def _is_question(c: str) -> bool:
        return c.endswith(('吗', '呢', '吧')) or bool(
            re.match(r'^(你|您)?(能|可以|会不会|是否)', c))

    # 2) 找「真正要的东西」：跳过引子、依据从句、光杆素材名、强调句
    keep: list[str] = []
    started = False
    for seg in segs:
        c = _clean_ask(seg)      # 先剥掉「那/你现在/帮我/一份」再判性质
        if not c:
            continue
        if not started:
            if _is_basis(c) or c in _MAT_WORDS:
                continue
            if re.fullmatch(_FILL, c) or len(re.sub(r'[^\u4e00-\u9fa5A-Za-z0-9]', '', c)) <= 2:
                continue
            if re.match(r'^(尤其|特别是|主要是|就是|只是|只|单)', c) and len(c) <= 14:
                continue
            started = True
        else:
            if _is_demand(c) or _is_basis(c) or _is_question(c) or c in _MAT_WORDS:
                break
        keep.append(c)
    t = ''.join(keep) if keep else raw

    t = _clean_ask(t)
    # 「你生成一个我看一看效果怎么样」这类尾巴不是标题（2026-12-08 实测：
    # 文件名叫《新能源运行管理方案包括运行控制和经济运行我看一看效果怎么样》）
    t = re.sub(r'(我看一看|我看看|我看下|看看效果|效果怎么样|效果如何|'
               r'行不行|好不好|你看一下).*$', '', t)
    # 3) 「关于」：公文文种保留（关于…的通知），工作文稿去掉（…方案）
    if t.startswith('关于') and genre not in _GW_GENRES:
        t = _clean_ask(t[2:])
    # 4) 「的」：公文规范用法保留，工作文稿删掉更像标题
    if genre not in _GW_GENRES and not t.startswith('关于'):
        t = t.replace('的', '')
    t = re.sub(r'一[份个篇段套]', '', t)   # 「提升的一个方案」→「提升方案」
    if t.startswith('我') and len(t) > 8:
        t = t[1:]
    if len(t) < 4:
        return genre or '文稿'
    t = t[:40]
    # 5) 补文种：只补一次，且不在「其他/文稿」这种通用体裁上乱贴
    if (genre and genre not in _SKIP_GENRE and genre not in t
            and len(t) < 24 and not t.endswith(_END_WORDS)):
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
        from kb_core.tools.doc_write import doc_write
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
        from kb_core import rag_utils as ru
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
        from kb_core.tools.xlsx_write import xlsx_write
        out = xlsx_write([{'name': '合规差异核查表',
                           'columns': ['序号'] + FIELDS + ['严重程度'],
                           'rows': rows,
                           'title': '合规差异核查表（本次流水线自动生成）'}],
                         filename='合规差异核查表')
        m = re.search(r'(/[^\s：]+\.xlsx)', out or '')
        return _into(m.group(1), out_dir, '合规差异核查表') if m else out
    except Exception as e:  # noqa: BLE001
        from kb_core import rag_utils as ru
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
    for w in draft_res.get('gate_warns') or []:
        n += 1
        lines.append('%d. **起草门禁警告**：%s  \n   - 处理：已照常出稿，请在定稿里核对'
                     % (n, str(w)[:160]))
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
         audit_result: dict, revise_res: dict, out_dir: str | None = None,
         run_root: str | None = None) -> dict:
    """步骤6。返回 4 个交付物路径 + 运行记录路径。"""
    materials = route_res.get('materials') or []
    out_dir = out_dir or os.path.join(OUT_ROOT, run_id)
    os.makedirs(out_dir, exist_ok=True)
    run_root = run_root or RUN_ROOT
    os.makedirs(run_root, exist_ok=True)
    title = _title_of(spec)

    sections = draft_res.get('sections') or []
    # 定稿用修订后的正文；章节结构按修订文本重新解析，保证一致
    if revise_res.get('text'):
        sections = draft_res.get('sections') or []
        from kb_core.writing.draft import _parse_sections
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
    run_json = os.path.join(run_root, '%s.json' % run_id)
    with open(run_json, 'w', encoding='utf-8') as f:
        json.dump(record, f, ensure_ascii=False, indent=1)
    record['run_json'] = run_json
    return record
