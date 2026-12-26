#!/usr/bin/env python3
"""tests/test_conv_sources.py — 对话来源分类与豆包导入（纯离线）。

不读正式归档：用临时目录 + monkeypatch config.CONV_DIR，
豆包文件用临时 Markdown 复现真实导出格式。

覆盖：
1. classify：doubao / dsh / bus / xiaomi / UUID / 未知 六种会话 id
2. summarize：四类计数、按 source 过滤、预览只留该来源
3. detail：按 source 过滤、未知日期/路径穿越返回 None
4. 豆包解析：分段不被正文里的 ### 打断、无会话 ID 的文件跳过
5. 导入幂等：跑两遍第二遍 added=0、（session,seq）不重复

跑法：./venv/bin/python tests/test_conv_sources.py
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

import config                      # noqa: E402
import rag_utils as ru             # noqa: E402
import conv_sources as cs          # noqa: E402
import conv_import_doubao as imp   # noqa: E402

FAILS = []


def check(name, ok, detail=''):
    print(('  ok  ' if ok else '  FAIL') + ' ' + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


DOUBAO_MD = """# 豆包 · 2026-10（第 1/2 部分）

> 会话 ID: 12839238943746 ｜ 创建: 2024-03-12 21:48 ｜ 消息数: 3

## 我（2026-10-02 16:44）

豆包啊，中卫的酒店附近有充电桩吗？

## 豆包（2026-10-02 16:44）

### 充电情况
酒店停车场没有桩。

## 我（2026-10-02 16:45）

那最近的快充在哪？
"""


def main():
    tmp = tempfile.mkdtemp(prefix='conv_src_')
    old_dir = config.CONV_DIR
    old_sources = config.SOURCES_DIR
    old_doubao_env = os.environ.get('KB_DOUBAO_DIR')
    try:
        config.CONV_DIR = tmp
        # 2.0.24 起豆包导入的源目录跟随知识根（config.SOURCES_DIR），
        # 可用 KB_DOUBAO_DIR 覆盖。测试必须同时隔离两者，不能只改旧 imp.BASE，
        # 否则会去扫正式源目录而不是这个临时目录。
        tmp_sources = os.path.join(tmp, 'sources')
        os.makedirs(tmp_sources, exist_ok=True)
        config.SOURCES_DIR = tmp_sources
        os.environ['KB_DOUBAO_DIR'] = tmp_sources
        check('导入源目录已隔离到临时目录', imp.src_root() == tmp_sources, imp.src_root())
        cs._cache.update({'sig': None, 'data': None})

        print('\n== classify 来源判定 ==')
        check('doubao', cs.classify('doubao:12839238943746') == 'doubao')
        check('dsh', cs.classify('dsh:abc123def456') == 'dsh')
        check('bus', cs.classify('bus') == 'babi')
        check('xiaomi', cs.classify('xiaomi') == 'babi')
        check('uuid → 巴比',
              cs.classify('24a80148-221f-4ada-bf5e-39b11ad5624e') == 'babi')
        check('未知 → other', cs.classify('some-random') == 'other')
        check('空 → other', cs.classify('') == 'other')

        print('\n== 豆包解析 ==')
        md = os.path.join(tmp, 'src.md')
        open(md, 'w', encoding='utf-8').write(DOUBAO_MD)
        rows = imp.parse_file(md)
        check('解析出 3 条', len(rows) == 3, len(rows))
        check('会话 id 正确', rows and rows[0][0] == 'doubao:12839238943746')
        check('角色：我=user', rows[0][1] == 'user')
        check('角色：豆包=assistant', rows[1][1] == 'assistant')
        check('### 不打断分段（第二条含小标题全文）', '### 充电情况' in rows[1][3])
        noid = os.path.join(tmp, 'noid.md')
        open(noid, 'w', encoding='utf-8').write('# 豆包文件-飞书链接索引\n')
        check('无会话 ID 的文件跳过', imp.parse_file(noid) == [])

        print('\n== 实时同步目录：文件名不含豆包也能识别 ==')
        # 实时守护按会话标题命名：2026-12-25 解决MacBook访问GitHub问题.md
        # 旧 find_files 只认文件名里的「豆包」，会漏掉 17/61 个真实会话。
        rt = os.path.join(tmp, 'realtime')
        os.makedirs(rt)
        title_md = os.path.join(rt, '2026-10-02 方案讨论.md')
        shutil.copy(md, title_md)
        open(os.path.join(rt, '普通笔记.md'), 'w', encoding='utf-8').write('# 普通笔记\n没有会话 ID\n')
        found = imp.find_files(rt)
        check('按会话 ID 找到标题命名的对话', found == [title_md], found)
        check('普通 md 不计入对话文件数', imp.count_transcripts(rt) == 1, imp.count_transcripts(rt))
        import conv_sync as sync_api
        ok, n, note = sync_api._count_doubao(rt)
        check('状态计数同样认导出文件', ok and n == 1, (ok, n, note))

        print('\n== 导入（幂等） ==')
        # 用临时 sources 目录模拟导出目录
        src_dir = os.path.join(tmp, 'sources', '2026-12')
        os.makedirs(src_dir, exist_ok=True)
        shutil.copy(md, os.path.join(src_dir, '2026-10 豆包.md'))
        r1 = imp.run(verbose=False)
        r2 = imp.run(verbose=False)
        check('首轮写入 3 条', r1['added'] == 3, r1)
        check('二轮幂等 0 条', r2['added'] == 0, r2)
        day_file = os.path.join(tmp, '2026-10-02.json')
        arr = ru.read_json(day_file, []) or []
        check('落到 2026-10-02', len(arr) == 3, len(arr))
        check('按时间排序', [m['time'] for m in arr] == ['16:44:00', '16:44:00', '16:45:00'])

        print('\n== summarize / detail ==')
        # 再塞一条 DSH 消息，构成两个来源
        arr.append({'session': 'dsh:abcdef123456', 'seq': 1, 'role': 'assistant',
                    'time': '17:00:00', 'ts': 1, 'text': 'DSH 的回答'})
        ru.write_json(day_file, arr)
        cs._cache.update({'sig': None, 'data': None})
        s = cs.summarize()
        counts = {x['key']: x['count'] for x in s['sources']}
        check('总数 4', s['total'] == 4, s['total'])
        check('豆包 3 / DSH 1',
              counts['doubao'] == 3 and counts['dsh'] == 1, counts)
        only = cs.summarize('doubao')
        check('按来源过滤：豆包 3 条', only['total'] == 3 and only['days'][0]['count'] == 3, only['total'])
        check('预览只留该来源',
              all(p['source'] == 'doubao' for d in only['days'] for p in d['preview']))
        d = cs.detail('2026-10-02', 'dsh')
        check('详情过滤 DSH 1 条', d['count'] == 1 and d['messages'][0]['sender'] == 'DSH')
        check('详情带 sender', d['messages'][0]['sender'] == 'DSH')
        check('未知日期返回 None', cs.detail('2099-01-01') is None)
        check('路径穿越返回 None', cs.detail('../etc') is None)
    finally:
        config.CONV_DIR = old_dir
        config.SOURCES_DIR = old_sources
        if old_doubao_env is None:
            os.environ.pop('KB_DOUBAO_DIR', None)
        else:
            os.environ['KB_DOUBAO_DIR'] = old_doubao_env
        cs._cache.update({'sig': None, 'data': None})
        shutil.rmtree(tmp, ignore_errors=True)

    print()
    if FAILS:
        print(f'失败 {len(FAILS)} 项: {FAILS}')
        return 1
    print('ALL PASS')
    return 0


if __name__ == '__main__':
    sys.exit(main())
