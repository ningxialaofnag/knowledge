#!/usr/bin/env python3
"""tests/test_long_doc_parallel.py — 章节并发（Q-17）回归。

串行写 6 章，用户要干等 3-5 分钟。各章之间本来没有硬依赖，可以并发，
但并发有两个坑必须守住，这个测试就是守它们：

  1. **承接不能丢**：同一批章节共用「上一批最后一段 + 已写章节交接卡」，
     批间仍然后接前。并发后任意两章都不能看到彼此的草稿（否则口径打架）。
  2. **一章失败不能拖垮全篇**：某章抛错，别的章照写，最后如实报哪章没写成。

另外验证：并发确实快（6 章 0.3s/章，串行 1.8s，3 路应压到 1 秒内）；
断点续写复用章节时不调模型（并发不能把复用的章又重写一遍）。
"""
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from agent.workflows import long_doc as LD  # noqa: E402

FAILED = []
CALLS = []          # 每次写章：{'head','tail','ledger','t0','t1'}
BOOM = set()        # 这些章节标题抛错


def ok(name, cond, detail=''):
    if cond:
        print(f'✓ {name}')
    else:
        FAILED.append(f'{name} {detail}')
        print(f'✗ {name} {detail}')


def eq(name, got, want):
    ok(name, got == want, f'期望 {want!r} 实际 {got!r}')


OUTLINE = [
    {'heading': '第一章 总则', 'level': 1, 'brief': '范围与依据'},
    {'heading': '第二章 管理职责', 'level': 1, 'brief': '分工'},
    {'heading': '第三章 风险辨识', 'level': 1, 'brief': '辨识方法'},
    {'heading': '第四章 隐患排查', 'level': 1, 'brief': '排查频次'},
    {'heading': '第五章 监督检查', 'level': 1, 'brief': '检查方式'},
    {'heading': '第六章 附则', 'level': 1, 'brief': '施行日期'},
]


def _fake_write_section(topic, plan, sec, ev, prev_tail, words, system,
                        ledger='', spec=None):
    t0 = time.time()
    time.sleep(0.3)                     # 假装在等模型
    if sec['heading'] in BOOM:
        raise RuntimeError('模型 502')
    head = sec['heading']
    CALLS.append({'head': head, 'tail': prev_tail, 'ledger': ledger,
                  't0': t0, 't1': time.time()})
    return {'paragraphs': [f'{head}的正文，承接：{prev_tail or "（无）"}'.ljust(40, '。')],
            'table': None, 'coverage': {'items': 2, 'missed': []}}


class _B:
    pass


def _patch():
    LD.write_section = _fake_write_section
    LD.gather_evidence = lambda *a, **k: []
    LD.gather_section_evidence = lambda *a, **k: []
    LD._refine_global = lambda *a, **k: {}
    LD.DRAFT_DIR = tempfile.mkdtemp(prefix='drafts-par-')
    import tools.doc_write as DW
    DW.build_document = lambda title, written, **kw: (_B(), len(written))
    DW.save_document = lambda b, title, filename='': (
        open(os.path.join(tempfile.gettempdir(), 'fake_par.docx'), 'w').close()
        or os.path.join(tempfile.gettempdir(), 'fake_par.docx'))
    import tools.doc_check as DC
    DC.check_document = lambda *a, **k: {'score': 90, 'issues': []}
    DC.check_standard_refs = lambda *a, **k: {'total': 0, 'verified': False, 'note': ''}
    os.environ['RAG_VERIFY_STANDARDS'] = '0'


def _run(fresh=True, **kw):
    CALLS.clear()
    return LD.generate('测试主题：某公司安全管理细则', outline=OUTLINE,
                       target_words=3600, filename='p.docx', fresh=fresh, **kw)


# --- 1. 并发确实快 ---------------------------------------------------------
print('\n== 并发速度 ==')
_patch()
os.environ['RAG_LONGDOC_CONCURRENCY'] = '3'
t0 = time.time()
r = _run()
elapsed = time.time() - t0
eq('六章都写出来', r.get('sections'), 6)
ok('没有失败章', not r.get('failed'), str(r.get('failed')))
ok(f'3 路并发 6 章耗时 {elapsed:.2f}s（串行需 ~1.8s）', elapsed < 1.3, f'{elapsed:.2f}s')
eq('模型调用次数=章节数', len(CALLS), 6)

# 并发度：同一时刻最多 3 个在跑
events = []
for c in CALLS:
    events.append((c['t0'], 1))
    events.append((c['t1'], -1))
events.sort()
cur = peak = 0
for _, d in events:
    cur += d
    peak = max(peak, cur)
ok(f'并发峰值 ≤3（实际 {peak}）', peak <= 3, str(peak))
ok('确实并发了（峰值 ≥2）', peak >= 2, str(peak))


# --- 2. 承接关系 -----------------------------------------------------------
print('\n== 章节承接 ==')
by_head = {c['head']: c for c in CALLS}
eq('第一章没有上一章', by_head['第一章 总则']['tail'], '')
# 第一批是 1-3 章：它们都应该看到空 tail
for h in ('第二章 管理职责', '第三章 风险辨识'):
    eq(f'{h} 与第一章同批，tail 为空', by_head[h]['tail'], '')
# 第二批（4-6 章）应看到第三章结尾
tail3 = '第三章 风险辨识的正文，承接：（无）'.ljust(40, '。')
eq('第四章看到的是上一批末章结尾', by_head['第四章 隐患排查']['tail'], tail3)
eq('第五章同批，tail 与第四章相同', by_head['第五章 监督检查']['tail'], tail3)
ok('第六章的交接卡含更早批次已写章节',
   '第一章 总则' in by_head['第六章 附则']['ledger'],
   by_head['第六章 附则']['ledger'][:60])
ok('交接卡不含同批未完成的章',
   '第五章' not in by_head['第四章 隐患排查']['ledger'],
   by_head['第四章 隐患排查']['ledger'][:60])


# --- 3. 并发写回的顺序 -----------------------------------------------------
print('\n== 结果顺序 ==')
class _Cap:
    pass


captured = {}


def _cap_build(title, written, **kw):
    captured['written'] = list(written)
    return _B(), len(written)


import tools.doc_write as DW2  # noqa: E402
DW2.build_document = _cap_build
_run()
heads = [w['heading'] for w in captured['written']]
eq('成文顺序与大纲一致', heads, [s['heading'] for s in OUTLINE])


# --- 4. 单章失败不影响其它章 ----------------------------------------------
print('\n== 失败隔离 ==')
BOOM.add('第三章 风险辨识')
r = _run()
BOOM.clear()
eq('其余五章照写', len([w for w in captured['written'] if w['paragraphs']]), 5)
ok('失败章被点名', any('风险辨识' in f for f in r.get('failed') or []),
   str(r.get('failed')))
eq('失败章位置仍是空的（不留占位字条）',
   [w['paragraphs'] for w in captured['written'] if w['heading'] == '第三章 风险辨识'],
   [[]])


# --- 5. 并发下断点续写只补缺章 --------------------------------------------
print('\n== 并发 + 续写 ==')
os.environ['RAG_LONGDOC_CONCURRENCY'] = '3'
r1 = _run()
eq('第一次全部现写', len(CALLS), 6)
r2 = _run(fresh=False)          # 同一主题同一大纲，第二次应全部复用
eq('第二次没有再调模型', len(CALLS), 0)
eq('第二次复用 6 章', r2.get('reused', 0), 6)

# 只点名重写一章：其余复用，模型只被调 1 次
CALLS.clear()
r3 = _run(fresh=False, rewrite_sections=['第五章 监督检查'])
eq('点名重写只调一次模型', len(CALLS), 1)
eq('重写的那一章就是点名的', CALLS[0]['head'], '第五章 监督检查')

# --- 6. 退回串行 -----------------------------------------------------------
print('\n== 串行开关 ==')
os.environ['RAG_LONGDOC_CONCURRENCY'] = '1'
CALLS.clear()
t0 = time.time()
r = LD.generate('另一个主题：某公司应急管理办法', outline=OUTLINE,
                target_words=3600, filename='s.docx', fresh=True)
el = time.time() - t0
ok(f'串行耗时 {el:.2f}s（应接近 1.8s）', el > 1.5, f'{el:.2f}s')
eq('串行下模型调用次数', len(CALLS), 6)
os.environ['RAG_LONGDOC_CONCURRENCY'] = '3'

print()
if FAILED:
    print(f'FAILED {len(FAILED)}:')
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('ALL PASS')
