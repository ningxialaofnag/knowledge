#!/usr/bin/env python3
"""tests/test_std_check.py — 引用标准核验（Q-12）回归。

这里**不打网络**：一个模块既要联网又要能天天跑测试，就只能把「取数」和
「判断」分开。所以测试全部替换 `_fetch`，用真实平台的返回样本（2026-12 实测
抓下来的形状）喂进去，验证判断逻辑：

  - GB/T 22239-2008 已废止 → 必须报「废止」并给出替代版本 22239-2019
  - GB/T 22239-2019 现行  → 不能误报
  - 标准号对、年份不存在  → 报「被代替」，指向现行版
  - GB 50xxx 工程建设标准 → 两个平台都不收录 → 只能记「未核」，不许判错
  - 平台 0 条             → 报「查无」
  - 断网                  → 全部「未核」，不判错
  - 正文提取              → 破折号/小写/多子号都要认，重复只算一个

跑：./venv/bin/python tests/test_std_check.py
"""
import json
import os
import sys

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE)

from tools import std_check as S  # noqa: E402

FAILED = []


def eq(name, got, want):
    if got != want:
        FAILED.append(f'{name}: 期望 {want!r}，实际 {got!r}')
        print(f'✗ {name}: 期望 {want!r}，实际 {got!r}')
    else:
        print(f'✓ {name}')


def ok(name, cond, detail=''):
    if not cond:
        FAILED.append(f'{name} {detail}')
        print(f'✗ {name} {detail}')
    else:
        print(f'✓ {name}')


# 用真实返回的字段形状造样本，别自己发明字段名
SAMR_DB = {
    'GB/T22239': {'total': 2, 'rows': [
        {'id': 'A1', 'C_STD_CODE': 'GB/T 22239-2019', 'C_C_NAME': '信息安全技术 网络安全等级保护基本要求',
         'STATE': '现行', 'ACT_DATE': '2019-12-01'},
        {'id': 'A2', 'C_STD_CODE': 'GB/T 22239-2008', 'C_C_NAME': '信息安全技术 信息系统安全等级保护基本要求',
         'STATE': '废止', 'ACT_DATE': '2008-11-01'},
    ]},
    'GB/T99999': {'total': 0, 'rows': []},
}

HBBA_DB = {
    'DL/T5009.3': {'total': 1, 'records': [
        {'code': 'DL/T 5009.3—2026', 'chName': '电力建设安全工作规程 第3部分：变电站', 'status': '现行'},
    ]},
    'DL/T5000': {'total': 0, 'records': []},
    'DL/T2222': {'total': 1, 'records': [
        {'code': 'DL/T 2222-2010', 'chName': '某旧规程', 'status': '废止'},
    ]},
}


def fake_json(url, data=None, timeout=None):
    if 'samr.gov.cn' in url:
        q = url.split('searchText=', 1)[1].split('&', 1)[0]
        import urllib.parse
        key = urllib.parse.unquote_plus(q).replace(' ', '').upper()
        return SAMR_DB.get(key, {'total': 0, 'rows': []})
    raw = (data or b'').decode() if isinstance(data, (bytes, bytearray)) else str(data or '')
    import urllib.parse
    params = urllib.parse.parse_qs(raw)
    key = ''.join((params.get('key') or [''])[0].split()).upper()
    return HBBA_DB.get(key, {'total': 0, 'records': []})


def fake_json_broken(url, data=None, timeout=None):
    raise OSError('网络不通')


def use(fn):
    S._json = fn


# --- 1. 号码提取 -----------------------------------------------------------
print('\n== 号码提取 ==')
items = S.extract_standards(
    '依据 GB/T 22239-2008、GB 50174-2017、DL/T 5009.3—2026、IEC 62443-3-3、'
    'gb/t 22239-2019 执行，另见 GB/T 22239-2008。')
codes = [(i['code'], i['year']) for i in items]
ok('破折号版本号能认出来', ('DL/T 5009.3', '2026') in codes, str(codes))
ok('小写标准号归一为大写', ('GB/T 22239', '2019') in codes, str(codes))
ok('重复引用只算一次', len(codes) == len(set(codes)), str(codes))
eq('提取条数', len(codes), 5)


# --- 2. 国家标准状态 -------------------------------------------------------
print('\n== 国家标准 ==')
use(fake_json)
r = S.lookup('GB/T 22239-2008')
eq('2008 版判废止', r['state'], '废止')
eq('给出替代版本', r['current'], 'GB/T 22239-2019')
ok('说明里写了替代版本', '2019' in r['note'], r['note'])

r = S.lookup('GB/T 22239-2019')
eq('2019 版判现行', r['state'], '现行')
eq('现行版不报问题', r['note'], '')

r = S.lookup('GB/T 22239', '2015')
eq('年份不存在指向现行版', r['state'], '被代替')
eq('指向的现行版本', r['current'], 'GB/T 22239-2019')

r = S.lookup('GB/T 99999-2020')
eq('库里没有的号判查无', r['state'], '查无')

r = S.lookup('GB 50174-2017')
eq('工程建设标准只记未核', r['state'], '未核')
ok('未核给出人工核实路径', '住建部' in r['note'], r['note'])


# --- 3. 行业标准 -----------------------------------------------------------
print('\n== 行业标准 ==')
r = S.lookup('DL/T 5009.3', '2026')
eq('行业标准能查到', r['state'], '现行')
ok('行业标准名称带回来', r['title'].startswith('电力建设安全工作规程'), r['title'])
r = S.lookup('DL/T 2222-2010')
eq('行业标准废止也认', r['state'], '废止')
r = S.lookup('DL/T 5000-2014')
eq('行业库查无', r['state'], '查无')


# --- 4. 汇总与结论 ---------------------------------------------------------
print('\n== 汇总 ==')
res = S.verify(text='按 GB/T 22239-2008 和 GB 50174-2017 设计，运行 GB/T 22239-2019。', limit=8)
eq('参与核验的号码数', res['total'], 3)
eq('实际核验数', res['checked'], 3)
ok('有问题的号码被挑出来', [p['code'] for p in res['problems']] == ['GB/T 22239'], str(res['problems']))
n = S.note(res)
ok('结论行点名废止项', '废止' in n and 'GB/T 22239' in n, n)

res_ok = S.verify(text='执行 GB/T 22239-2019。', limit=8)
ok('全部现行时结论正面', '均为现行' in S.note(res_ok), S.note(res_ok))


# --- 5. 断网不能误判 -------------------------------------------------------
print('\n== 断网容错 ==')
use(fake_json_broken)
r = S.lookup('GB/T 22239-2008')
eq('断网记未核', r['state'], '未核')
ok('断网说明原因', '查询失败' in r['note'], r['note'])
res = S.verify(text='按 GB/T 22239-2008 执行。', limit=4)
ok('断网时整体标 offline', res['offline'] is True, str(res.get('offline')))
ok('断网不产生「有问题」', res['problems'] == [], str(res['problems']))
ok('断网结论说明未核实', '未核实' in S.note(res), S.note(res))


# --- 6. doc_check 接线 ----------------------------------------------------
print('\n== 接入 doc_check ==')
use(fake_json)
from tools.doc_check import check_standard_refs, Issue  # noqa: E402


class _P(dict):
    pass


paras = [_P(i=0, text='系统应符合 GB/T 22239-2008 要求，机房按 GB 50174-2017 建设。')]
issues = []
std = check_standard_refs(paras, issues, online=False)
eq('离线只统计不判错', std['total'], 2)
ok('离线说明可联网核', 'verify_standards' in std['note'], std['note'])
eq('离线不产出问题', len(issues), 0)

issues = []
std = check_standard_refs(paras, issues, online=True, limit=4)
ok('联网后判出废止', any(i.code == 'std_obsolete' for i in issues),
   str([(i.code, i.excerpt) for i in issues]))
ok('废止项严重级为 high', any(i.severity == 'high' for i in issues), str(issues))

# 引用正确时不产生问题
issues2 = []
check_standard_refs([_P(i=0, text='系统应符合 GB/T 22239-2019 要求。')], issues2, online=True)
eq('现行标准不报错', len(issues2), 0)


# --- 7. 工具注册 ----------------------------------------------------------
print('\n== 工具注册 ==')
from tools.registry import registry, load_builtin_tools  # noqa: E402
load_builtin_tools()
names = registry.names()
ok('std_check 已注册', 'std_check' in names, str(sorted(names)))
ok('web_search 已注册', 'web_search' in names, str(sorted(names)))


# --- 8. 工具层两个坑（2026-12-06 实测踩到） --------------------------------
print('\n== 工具层 ==')
use(fake_json)
r = registry.invoke('std_check', {'code': 'GB/T 22239-2008'})
ok('查出废止不能算工具失败（ok=False 被注册表当异常）', r.status == 'ok',
   f'{r.status}: {r.error[:80]}')
import json as _json  # noqa: E402
d = _json.loads(r.content)
ok('工具结果里带 all_current', d.get('all_current') is False, str(d.get('all_current')))
ok('工具结果给出替代版本', any(i.get('current') == 'GB/T 22239-2019'
                                for i in d.get('items') or []), str(d.get('items')))

r2 = registry.invoke('std_check', {'code': 'GB/T 22239-2019、DL/T 5009.3—2026'})
d2 = _json.loads(r2.content)
ok('顿号能分隔多个标准号', d2['total'] == 2, str(d2['total']))
ok('标准号内部的空格不被拆开',
   all(' ' in i['code'] or '.' in i['code'] for i in d2['items']),
   str([i['code'] for i in d2['items']]))
ok('两个都判现行', d2.get('all_current') is True, str(d2.get('all_current')))

print()
if FAILED:
    print(f'FAILED {len(FAILED)}:')
    for f in FAILED:
        print('  -', f)
    sys.exit(1)
print('ALL PASS')
