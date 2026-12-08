#!/usr/bin/env python3
"""writing_v2.revise — 步骤5：依据核查表修订（保留痕迹）。

只改核查表点出来的地方，别顺手重写全文（那样等于没审）。
每条改动都留 before/after/理由/对应核查表行号，最后出一张痕迹表。
"""
from __future__ import annotations

import re


def _replace_once(text: str, before: str, after: str) -> tuple[str, bool]:
    """按核查表的「原文片段」精确定位替换；片段被截断过就按前 30 字找。"""
    if not before or not after:
        return text, False
    if before in text:
        return text.replace(before, after, 1), True
    probe = before[:30]
    if len(probe) >= 8 and probe in text:
        i = text.find(probe)
        # 找到该句边界再替换，避免把半句换掉
        end = min(len(text), i + len(before))
        for mark in ('】', '。', '\n'):
            j = text.find(mark, i)
            if j > i:
                end = min(end, j + 1) if mark == '】' else max(end, j)
                break
        return text[:i] + after + text[end:], True
    return text, False


def revise(text: str, audit_result: dict) -> dict:
    """步骤5。返回 {'text','changes','diff_md','applied','skipped'}。"""
    out = text or ''
    changes, skipped = [], []
    rows = audit_result.get('rows') or []
    for i, r in enumerate(rows, 1):
        frag = (r.get('原文片段') or '').strip()
        fix = (r.get('修改建议') or '').strip()
        if not frag or not fix or fix == '—':
            skipped.append({'row': i, 'frag': frag, 'reason': '核查表未给出可执行改法'})
            continue
        # 「补检索/删除或改待核实」这类不是可替换文本，保留原句并加待确认标记
        if any(k in fix for k in ('补检索', '删除', '核对后改写', '待确认', '补写该章节')):
            new_frag = frag
            # 已经打过「无检索依据」或「待确认」标记的句子不再重复追加：
            # 原判断写的是 '【待确认】'，而实际追加的是「【待确认：…】」，
            # 永远匹配不上，于是每轮都给同一句再贴一个标签（实测一句话挂三个）。
            if '【待确认' not in frag and '无检索依据' not in frag:
                new_frag = frag + '【待确认：' + fix[:40] + '】'
            if new_frag == frag:
                # 已经标过：不重复追加，也别记成一次「改动」（否则痕迹表里全是空改动）
                skipped.append({'row': i, 'frag': frag,
                                'reason': '该句已带待确认/无依据标记，无需重复追加'})
                continue
            out2, ok = _replace_once(out, frag, new_frag)
            if ok:
                out = out2
                changes.append({'row': i, 'before': frag, 'after': new_frag,
                                'reason': fix, 'kind': '标注待确认'})
            else:
                skipped.append({'row': i, 'frag': frag, 'reason': '原文片段在草稿中定位不到'})
            continue
        # 标准号补年代号这类：把 fix 里的新标准号搬回原句
        out2, ok = _replace_once(out, frag, fix)
        if ok:
            out = out2
            changes.append({'row': i, 'before': frag, 'after': fix,
                            'reason': fix, 'kind': '按规范改写'})
        else:
            skipped.append({'row': i, 'frag': frag, 'reason': '原文片段在草稿中定位不到'})
    return {'text': out, 'changes': changes, 'skipped': skipped,
            'applied': len(changes), 'diff_md': to_diff_md(changes)}


def to_diff_md(changes: list[dict]) -> str:
    if not changes:
        return '本轮无需改动（核查表未给出可执行改法）。'
    out = ['| # | 核查表行 | 改前 | 改后 | 理由 |', '|---|---|---|---|---|']
    for i, c in enumerate(changes, 1):
        out.append('| %d | %s | %s | %s | %s |' % (
            i, c.get('row', ''), _c(c.get('before')), _c(c.get('after')), _c(c.get('reason'))))
    return '\n'.join(out)


def _c(s):
    return str(s or '').replace('|', '／').replace('\n', ' ')[:160]
