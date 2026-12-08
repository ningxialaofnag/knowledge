#!/usr/bin/env python3
"""交付契约测试：格式判定、兜底成型、验收。

这些测试守的是一条底线：**用户拿到的永远是一个能打开的文件**。
判错格式（该交 Word 却回了一段聊天）和兜底成型失败（生成的 docx 打不开）
都是致命问题，所以每条都要有断言。

跑法：venv/bin/python tests/test_delivery.py
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# 交付目录指到临时目录：这些测试会真的写出 docx/xlsx/pptx，早先直接落在用户的
# exports/ 里（跑一遍测试多出 20 个「年度工作汇报 / 考核指标 / 网络安全管理细则」）。
import tempfile  # noqa: E402
_TEST_EXPORTS = tempfile.mkdtemp(prefix='dlv-exports-')
os.environ['RAG_EXPORT_DIR'] = _TEST_EXPORTS

from agent import delivery as DL  # noqa: E402


def t_detect():
    cases = [
        ('帮我写一份公司网络安全管理制度，要覆盖账号、数据、应急', 'docx', 'zhidu'),
        ('起草一份 2026 年迎峰度夏保供电实施方案', 'docx', 'fangan'),
        ('出一份 10 页的年度工作汇报 PPT', 'pptx', ''),
        ('把这些设备做成 excel 台账', 'xlsx', ''),
        ('编一份招标文件，含资格条件和评分办法', 'docx', 'zhaobiao'),
        ('写一份关于召开安全生产会议的通知', 'docx', 'gongwen'),
        ('导出成 PDF 给我', 'pdf', ''),
        # 提问不是交付：不能因为出现「制度」就硬塞一个 docx
        ('这个制度怎么理解？', 'chat', ''),
        ('我们有哪些管理制度？', 'chat', ''),
        ('', 'chat', ''),
        # 文种里的「表/清单」是正文的一节，不是要交 Excel。
        # 2026-12-05 实测：一份 1800 字的招标需求因为写了「备品备件清单」，
        # 整轮被判成 xlsx，模型回了「要的是 Excel 表格，请再让我写一次」。
        ('帮我写一份完整的招标文件，评分标准要做成表，附备品备件清单', 'docx', 'zhaobiao'),
        ('写个管理制度，后面附考核表', 'docx', 'zhidu'),
        ('写一份巡检方案，进度表和人员表都要有', 'docx', 'fangan'),
        # 但用户明确说「整理成表格 / Excel」时，格式优先
        ('把这份制度整理成表格', 'xlsx', ''),
        ('设备台账导成 excel', 'xlsx', ''),
    ]
    for text, kind, doctype in cases:
        c = DL.detect(text)
        assert c['kind'] == kind, f'{text!r} 判成 {c["kind"]}，应为 {kind}（{c["reason"]}）'
        if doctype:
            assert c['doctype'] == doctype, f'{text!r} 文种 {c["doctype"]}，应为 {doctype}'
    print(f'  detect：{len(cases)} 条通过')


def t_note():
    c = DL.detect('帮我写一份信息安全管理制度')
    note = DL.contract_note(c)
    assert '.docx' in note and 'doc_long_write' in note, note
    assert 'Markdown' in note
    assert DL.contract_note({'kind': 'chat'}) == ''
    print('  contract_note：通过')


MD = """# 网络安全管理细则

## 一、总则

为规范公司网络安全管理，依据《网络安全法》制定本细则。

## 二、职责分工

网络安全管理由信息安全办公室归口负责，各部门配合。

| 主体 | 职责 | 责任岗位 | 对应条款 |
|---|---|---|---|
| 信息安全办公室 | 统筹制度建设与检查 | 安全专责 | 第二条 |
| 各部门 | 落实本部门措施 | 部门负责人 | 第三条 |
| 运维班组 | 设备配置与巡检 | 班组长 | 第四条 |

## 三、账号管理

### （一）开通与回收

账号实行一人一号，由系统管理员在 2 个工作日内开通。离职人员账号由人力资源部在办结离职手续当日通知停用，停用记录留存 3 年。

### （二）权限复核

每季度末由信息安全办公室组织一次权限复核，复核记录归入账号台账，留存 3 年。

## 四、数据备份

生产数据每日 24:00 前完成增量备份，备份文件异地保存。每月 5 日前核对一次可恢复性并记录结果，核对记录报信息安全办公室备案。

## 五、考核

每年 12 月组织一次考核，考核结果纳入部门年度绩效。考核指标见表。

| 指标 | 计算口径 | 目标值 | 权重 |
|---|---|---|---|
| 账号合规率 | 合规账号数/账号总数 | 100% | 30 |
| 备份成功率 | 成功次数/应备份次数 | 99.5% | 30 |
| 隐患整改率 | 按期整改数/发现数 | 100% | 40 |
"""


def t_materialize_docx():
    path = DL.materialize_docx(MD)
    assert path and os.path.isfile(path), '兜底成型没有产出文件'
    assert path.endswith('.docx')
    c = {'kind': 'docx', 'doctype': 'zhidu', 'min_chars': 800, 'min_tables': 1}
    v = DL.verify(c, path)
    assert v['facts']['chars'] > 300, v['facts']
    assert v['facts']['tables'] >= 2, f'两张 Markdown 表应变成两张 Word 表：{v["facts"]}'
    assert v['facts']['headings'] >= 4, f'标题层级丢了：{v["facts"]}'
    assert v['ok'], v['problems']
    prof = (v.get('quality') or {}).get('professional') or {}
    assert prof.get('score'), '没有算内行度'
    print(f'  materialize_docx：{v["facts"]} 内行度 {prof["score"]}')
    return path


def t_materialize_xlsx():
    path = DL.materialize_xlsx(MD, '考核指标')
    assert path and os.path.isfile(path)
    v = DL.verify({'kind': 'xlsx'}, path)
    assert v['facts']['sheets'] >= 2, v['facts']
    assert v['ok'], v['problems']
    print(f'  materialize_xlsx：{v["facts"]}')


def t_materialize_pptx():
    md = '# 年度工作汇报\n\n## 一、总体情况\n\n- 完成检修 128 项\n- 供电可靠率 99.98%\n\n## 二、下一步\n\n- 推进配网自动化\n- 完成 3 座变电站改造\n'
    path = DL.materialize_pptx(md, '年度工作汇报')
    assert path and os.path.isfile(path)
    v = DL.verify({'kind': 'pptx'}, path)
    assert v['facts']['slides'] >= 3, f'封面 + 两页正文：{v["facts"]}'
    assert v['ok'], v['problems']
    print(f'  materialize_pptx：{v["facts"]}')


def t_enforce_fallback():
    c = DL.detect('帮我写一份信息安全管理制度')
    r = DL.enforce(c, [], MD)
    assert r['materialized'], '对话正文没有兜底成型'
    assert r['ok'], r['problems']
    assert os.path.isfile(r['path'])
    assert '交付' in r['note']
    print('  enforce：裸正文 → 自动落成 docx，通过')


def t_enforce_rejects_empty():
    c = {'kind': 'docx', 'doctype': '', 'min_chars': 800, 'min_tables': 0}
    r = DL.enforce(c, [], '好的，我马上为您生成。')
    assert not r['ok'], '一句空话被当成交付了'
    assert '没有产出文件' in r['note'] or '没生成文件' in r['note'], r['note']
    print('  enforce：空交付被拦下')


def t_verify_broken_file():
    import tempfile
    fd, p = tempfile.mkstemp(suffix='.docx')
    os.write(fd, b'not a zip')
    os.close(fd)
    v = DL.verify({'kind': 'docx'}, p)
    assert not v['ok'] and 'Office' in v['problems'][0]['text'], v
    os.unlink(p)
    print('  verify：坏文件被识别')


def main():
    print('交付契约测试')
    t_detect()
    t_note()
    t_materialize_docx()
    t_materialize_xlsx()
    t_materialize_pptx()
    t_enforce_fallback()
    t_enforce_rejects_empty()
    t_verify_broken_file()
    print('全部通过')


if __name__ == '__main__':
    main()

# --- 附表不能当主交付物（Q-50，2026-12-06 实测） ---------------------------
def t_byproduct_not_main():
    """doc_revise 同时产出「改稿」和「对比稿」时，交付物必须是改稿。

    实测经过：模型对一份 4000 字细则调 doc_revise 做格式清理，收尾时把
    **对比稿**（两段说明 + 一张对照表）当成交付物发出去，质检对着它打 88 分
    还报「没有分章标题」。用户拿到的是"改了什么"，不是"改成了什么"。
    """
    import tempfile, os, time
    from agent.delivery import pick_file, is_byproduct
    d = tempfile.mkdtemp(prefix='byp-')
    main = os.path.join(d, '某细则_改稿_1.docx')
    diff = os.path.join(d, '某细则_对比稿_1.docx')
    for p in (main, diff):
        open(p, 'w').close()
    # 对比稿更新（doc_revise 先写改稿、后写对比稿）
    now = time.time()
    os.utime(main, (now - 2, now - 2))
    os.utime(diff, (now, now))
    c = {'kind': 'docx', 'doctype': '', 'min_chars': 0, 'min_tables': 0}
    assert is_byproduct(diff) and not is_byproduct(main)
    got = pick_file([main, diff], 'docx')
    assert got == main, f'应该交改稿，实际 {os.path.basename(got)}'
    # 只有对比稿时仍然要交付（不能因为它是附表就什么都不给）
    assert pick_file([diff], 'docx') == diff
    print('  ok 对比稿不抢占主交付物，只有对比稿时照交')


for _fn in [t_byproduct_not_main]:
    _fn()


# --- 占位符要出现在交付说明里（Q-55，2026-12-06 实测） -----------------------
def t_placeholder_surfaced():
    """没配单位时，落款/日期/文号是占位符——交付说明必须点出来。

    实测经过：写了一份通知，末尾印着「××公司设备管理部」「2026年12月×日」、
    文号是「××设备〔2026〕××号」，质检给 98 分（那版根本查不出这种写法），
    交付说明一个字没提，用户以为成了。
    """
    import tempfile
    from docx import Document
    d = tempfile.mkdtemp(prefix='ph-')
    p = os.path.join(d, '关于XX工作的通知.docx')
    doc = Document()
    doc.add_paragraph('关于开展冬季设备安全检查的通知')
    doc.add_paragraph('××设备〔2026〕××号')
    doc.add_paragraph('一、检查范围')
    for _ in range(6):
        doc.add_paragraph('各所属单位要按清单逐项核查，发现问题当日登记并限期整改，'
                          '整改完成后由运维班组复验并留存记录，10 个工作日内报回。')
    doc.add_paragraph('××公司设备管理部')
    doc.add_paragraph('2026年12月×日')
    doc.save(p)

    v = DL.verify({'kind': 'docx', 'doctype': '', 'min_chars': 0, 'min_tables': 0}, p)
    texts = ' '.join(x['text'] for x in v['problems'])
    assert '占位符' in texts, v['problems']
    assert 'profile_set' in texts, '得告诉用户怎么一次配好'
    # 交付说明（用户真正读的那段）里也要有，不能只藏在 problems 里
    c = {'kind': 'docx', 'doctype': '', 'min_chars': 0, 'min_tables': 0}
    note = DL._verdict_note(c, p, v, False, '')
    assert '占位符' in note, note
    os.unlink(p)
    print('  ok 占位符出现在交付说明里')


for _fn in [t_placeholder_surfaced]:
    _fn()
