#!/usr/bin/env python3
"""eval_answer.py — 「答得准不准」的自动评测（Q-60）。

为什么要有这个：修了那么多代码、测试全绿，只证明「不出错」，不证明「答得对」。
2026-12-06 用户的原话是「既要准确又智能，能完善地输出用户想要的结果」——那就得
拿真问题去问、拿原文去核，把数字摆出来。

怎么判分（全部可机检，不靠模型自评）：
  evidence  题库里的确切事实（数字/名称）在检索到的证据里出现了吗 → 捞到没有
  answer    出现在最终回答里了吗                                → 答对没有
  fabric    回答里出现的数字，有没有在证据里找不到的            → 编没编数
  refused   明明证据就在，却答「没有足够信息」                  → 白捞了

题库在 tools/eval_questions.json，答案从资料原文抄出来，问句里不点文件名，
所以「答对」只能靠检索 + 归纳，不能靠猜文件名。

跑法：
  ./venv/bin/python tools/eval_answer.py              # 打表
  ./venv/bin/python tools/eval_answer.py --md logs/x.md  # 另存一份 Markdown
"""
from __future__ import annotations

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config

BANK = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'eval_questions.json')
NUM_RE = re.compile(r'\d+(?:\.\d+)?')
# 引用编号 [1]、[2] 不是「数字」，不剥掉会被当成编造（实测：回答里每个引用都被
# 判成凭空冒出的数字，误报率 100%）。
CITE_RE = re.compile(r'\[\s*\d+(?:\s*[,，]\s*\d+)*\s*\]')
REFUSE_RE = re.compile(r'没有足够信息|无法回答|未找到|没有检索到|不足以回答'
                       r'|未提及|没提到|未提到|没有提到|未涉及|没有涉及')


def load_bank(path: str = BANK) -> list[dict]:
    with open(path, 'r', encoding='utf-8') as f:
        d = json.load(f)
    return d.get('questions') or []


def _nums(text: str) -> list[str]:
    """取文本里的数字（先去掉 [1][2] 这种引用编号）。"""
    return NUM_RE.findall(CITE_RE.sub(' ', text or ''))


def judge(item: dict, res: dict) -> dict:
    """一条评测的判分。纯函数，方便单测。

    两个坑是实测踩出来的：
      ① 回答里每个 `[1][2]` 引用编号都被当成数字，等于给每条回答记一次「编造」；
      ② 有的回答开头就写「知识库中没有足够信息」，后面「要点」里却又抄到了数字——
         这种不算答对（用户读到的第一句就是不知道）。
    """
    expect = str(item.get('expect') or '')
    ev = ' '.join(str(e.get('text') or '') + ' ' + str(e.get('source') or '')
                  for e in (res.get('evidence') or []))
    ans = str(res.get('answer') or '')
    ev_nums = set(_nums(ev))
    fake = [n for n in _nums(ans) if n not in ev_nums and n != expect]
    refused = bool(REFUSE_RE.search(ans[:120]))
    ev_by_n = {int(e.get('n')): str(e.get('text') or '')
               for e in (res.get('evidence') or []) if e.get('n')}
    refs = [int(x) for x in re.findall(r'\[(\d+)\]', ans)]
    cited = ' '.join(ev_by_n.get(i, '') for i in refs)
    return {
        'q': item.get('q'),
        'topic': item.get('topic') or '',
        'expect': expect,
        'evidence': expect in ev if expect else False,
        'answer': bool(expect) and (expect in ans) and not refused,
        'cited_ok': (expect in cited) if (expect and refs) else False,
        'refs': len(refs),
        'refused': refused,
        'fabricated': fake[:6],
        'evidence_n': len(res.get('evidence') or []),
        'mode': res.get('mode') or '',
    }


def run_one(item: dict, ask=None) -> dict:
    ask = ask or _http_ask
    t0 = time.time()
    res = ask(item['q'])
    row = judge(item, res)
    row['seconds'] = round(time.time() - t0, 1)
    row['answer_head'] = str(res.get('answer') or '').replace('\n', ' ')[:160]
    return row


def _http_ask(q: str) -> dict:
    import urllib.request
    url = os.environ.get('KB_ASK_URL', 'http://127.0.0.1:8765/api/ask')
    body = json.dumps({'q': q, 'k': 6}).encode()
    req = urllib.request.Request(url, data=body,
                                headers={'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=180) as r:
        return json.loads(r.read().decode())


def summarize(rows: list[dict]) -> dict:
    n = len(rows) or 1
    got = sum(1 for r in rows if r['answer'])
    rec = sum(1 for r in rows if r['evidence'])
    fake = sum(1 for r in rows if r['fabricated'])
    refused = sum(1 for r in rows if r['refused'] and r['evidence'])
    cited = sum(1 for r in rows if r.get('cited_ok'))
    return {'n': len(rows), 'correct': got, 'acc': round(got / n * 100, 1),
            'recall': round(rec / n * 100, 1), 'fabricated': fake,
            'cited': cited, 'cited_rate': round(cited / n * 100, 1),
            'refused_but_found': refused,
            'avg_seconds': round(sum(r['seconds'] for r in rows) / n, 1)}


def to_markdown(rows: list[dict], s: dict) -> str:
    out = ['# 知识中枢问答评测', '',
           f"- 共 {s['n']} 次作答（{len({r['q'] for r in rows})} 题 × "
           f"{len({r.get('round', 1) for r in rows})} 遍）｜"
           f"答对 **{s['correct']}**（{s['acc']}%）｜"
           f"检索命中 {s['recall']}%｜引用对得上出处 {s.get('cited_rate', 0)}%｜"
           f"编造数字 {s['fabricated']} 条｜"
           f"证据在却答不知道 {s['refused_but_found']} 条｜平均 {s['avg_seconds']}s", '',
           '| # | 问题 | 期望 | 捞到 | 答对 | 编数 | 耗时 | 回答开头 |',
           '|---|---|---|---|---|---|---|---|']
    for i, r in enumerate(rows, 1):
        out.append('| %d | %s | %s | %s | %s | %s | %ss | %s |' % (
            i, r['q'], r['expect'], '✓' if r['evidence'] else '✗',
            '✓' if r['answer'] else '✗',
            ','.join(r['fabricated']) or '-', r['seconds'],
            r['answer_head'][:70].replace('|', '/')))
    return '\n'.join(out)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    bank = load_bank()
    if '--limit' in argv:
        bank = bank[:int(argv[argv.index('--limit') + 1])]
    repeat = int(argv[argv.index('--repeat') + 1]) if '--repeat' in argv else 1
    rows = []
    for rnd in range(repeat):
        print(f'\n===== 第 {rnd + 1} 遍 =====', flush=True)
        for i, item in enumerate(bank, 1):
            print(f'[{i}/{len(bank)}] {item["q"]}', flush=True)
            row = run_one(item)
            row['round'] = rnd + 1
            rows.append(row)
    s = summarize(rows)
    for r in rows:
        print('  %s 捞到%s 答对%s 编数%s %ss  %s' % (
            r['q'][:26].ljust(26), '✓' if r['evidence'] else '✗',
            '✓' if r['answer'] else '✗', ','.join(r['fabricated']) or '-',
            r['seconds'], r['answer_head'][:70]))
    print('\n答对 %d/%d（%s%%）｜检索命中 %s%%｜引用对得上出处 %s%%｜编造数字 %d 条｜平均 %ss'
          % (s['correct'], s['n'], s['acc'], s['recall'], s['cited_rate'],
             s['fabricated'], s['avg_seconds']))
    if repeat > 1:
        # 同题多跑几遍：哪些题「这次对、下次不对」，比总正确率更说明问题
        by_q = {}
        for r in rows:
            by_q.setdefault(r['q'], []).append(r['answer'])
        flip = [q for q, v in by_q.items() if len(set(v)) > 1]
        print('稳定性：%d 题里 %d 题出现「一次对一次不对」%s'
              % (len(by_q), len(flip), ('：' + '；'.join(flip[:4])) if flip else ''))
    if '--md' in argv:
        out = argv[argv.index('--md') + 1]
        os.makedirs(os.path.dirname(out) or '.', exist_ok=True)
        with open(out, 'w', encoding='utf-8') as f:
            f.write(to_markdown(rows, s))
        print('已写', out)
    return 0 if s['correct'] == s['n'] else 1


if __name__ == '__main__':
    sys.exit(main())
