#!/usr/bin/env python3
"""tests/test_worklib_policy.py — 成稿库入库口径：只收定稿正文。

用户口径（2026-12-08）：「只收藏定稿啊，过程产物不需要。」

为什么要有这条：2026-12-08 出过一次自我污染——审稿建议里的笔误
「GB/T22239—2239」随定稿进了库，成了知识页，下一轮写作把它当 Tier1
「过往定稿」召回，于是正文里照抄了这句并不存在的标准号更新建议。
只要过程产物能进库，这个回路就会一直转。

这一组钉住四件事：
  1. 过程产物（审稿意见/核查表/疑点清单/素材索引）进不了成稿库
  2. 定稿正文照常入库
  3. 手工入库工具 kb_ingest 也不收过程产物
  4. 污染条目能被 forget 四处删干净（索引/正文/知识页）

跑法：./venv/bin/python tests/test_worklib_policy.py
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)
os.chdir(BASE)
os.environ['WORKLIB_DISABLE'] = '1'          # 不写真实向量库

import config                       # noqa: E402
import work_library as WL           # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def raises(fn):
    try:
        fn()
    except Exception as e:                    # noqa: BLE001
        return e
    return None


def main():
    tmp = tempfile.mkdtemp(prefix='wlp_')
    old = {'DATA_DIR': config.DATA_DIR, 'WORKDOCS_DIR': config.WORKDOCS_DIR,
           'KPAGE_DIR': config.KPAGE_DIR}
    config.DATA_DIR = tmp
    config.WORKDOCS_DIR = os.path.join(tmp, 'workdocs')
    config.KPAGE_DIR = os.path.join(tmp, 'kpages')
    os.makedirs(config.WORKDOCS_DIR, exist_ok=True)
    os.makedirs(config.KPAGE_DIR, exist_ok=True)
    WL.DIR = os.path.join(tmp, 'worklib')
    WL.INDEX = os.path.join(WL.DIR, 'index.json')

    print('\n[1] 认定过程产物')
    for t in ('审稿意见_定稿', '合规差异核查表', '疑点清单', '素材索引清单',
              '复核报告', '流水线运行报表'):
        check('拦住标题「%s」' % t, WL.is_artifact(t) is True)
    for t in ('通知_定稿', '方案_定稿', '立项建议书_定稿'):
        check('放行标题「%s」' % t, WL.is_artifact(t) is False)
    check('正文开头是核查表也能认出来',
          WL.is_artifact('通知_定稿', '合规差异核查表\n\n原文片段 | 规范原文') is True)
    check('正常定稿正文不误伤',
          WL.is_artifact('通知_定稿', '关于开展冬季设备安全检查的通知\n\n为落实……') is False)

    print('\n[2] 过程产物进不了成稿库')
    body = '关于开展冬季设备安全检查的通知\n\n为落实冬季设备安全运行要求……'
    e = raises(lambda: WL.add_output('审稿意见_定稿', body))
    check('标题是审稿意见 → 拒绝', isinstance(e, ValueError), repr(e))
    check('拒绝时不留条目', len(WL.docs(kind='output')) == 0, WL.docs())
    e = raises(lambda: WL.add_output('通知_定稿', '合规差异核查表\n\n原文片段 | 规范原文'))
    check('正文是核查表 → 拒绝', isinstance(e, ValueError), repr(e))

    print('\n[3] 定稿照常入库')
    r = WL.add_output('通知_定稿', body, task='写个冬季设备安全检查通知')
    check('定稿入库成功', bool(r.get('id')), r)
    check('落盘在成稿目录', str(r.get('source', '')).startswith(WL.SRC_OUT), r.get('source'))
    check('索引里只有这一条', len(WL.docs(kind='output')) == 1)

    print('\n[4] kb_ingest 也不收过程产物')
    try:
        from tools import kb_ingest as KI
        hit = bool(KI._ARTIFACT.search('审稿意见'))
        miss = bool(KI._ARTIFACT.search('关于XX的通知'))
        check('手工入库工具认得出过程产物', hit is True)
        check('手工入库工具不误伤正常标题', miss is False)
    except Exception as e:                    # noqa: BLE001
        check('工具模块可导入', False, repr(e))

    print('\n[5] 污染条目能删干净')
    kp_path = os.path.join(config.KPAGE_DIR, r['kpage'] + '.json')
    md_path = os.path.join(config.WORKDOCS_DIR, r['source'])
    check('删前文件与知识页都在', os.path.isfile(md_path) and os.path.isfile(kp_path))
    out = WL.forget(r['id'])
    check('索引里没了', WL.get(r['id']) is None)
    check('正文 md 删掉了', not os.path.isfile(md_path))
    check('知识页删掉了', not os.path.isfile(kp_path))
    check('撤销记录写明删了什么', 'index' in out['removed'] and 'file' in out['removed']
          and 'kpage' in out['removed'], out)
    e = raises(lambda: WL.forget(r['id']))
    check('删不存在的条目报 KeyError', isinstance(e, KeyError), repr(e))

    for k, v in old.items():
        setattr(config, k, v)
    shutil.rmtree(tmp, ignore_errors=True)
    print('\n%s' % ('全部通过' if not FAILS else '失败 %d 项: %s' % (len(FAILS), FAILS)))
    return 1 if FAILS else 0


if __name__ == '__main__':
    sys.exit(main())
