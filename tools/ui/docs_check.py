#!/usr/bin/env python3
"""P3 文档管理断言：桌面全列不横滚、窄屏目录抽屉、手机卡片列表与操作可达。

用法:
    ./venv/bin/python tools/ui/docs_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着（改完先提交再 ./restart_app.sh）。
"""
from __future__ import annotations

import os
import sys

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []


def check(name: str, ok: bool, detail: str = '') -> None:
    print(('  ok   ' if ok else '  FAIL ') + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _chromium() -> str:
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ]
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def info(pg, js: str):
    return pg.evaluate(js)


def wait_docs(pg) -> None:
    pg.goto(BASE + '/?page=docs', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_timeout(2600)
    try:
        pg.wait_for_function(
            "() => document.querySelectorAll('#fsBody tr').length > 3"
            " && !document.querySelector('#fsBody .loading')",
            timeout=20000,
        )
    except Exception:
        pass


def metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const sc = q('#v-docs .table-scroll');
      const wrap = q('#v-docs .fs-wrap');
      const tree = q('#v-docs .fs-tree');
      const ops = q('#v-docs .fs-ops');
      const tools = q('#v-docs .fs-tools');
      const tr = q('#v-docs .table');
      const main = q('#v-docs .fs-main');
      const ths = [...document.querySelectorAll('#v-docs .table thead th')]
        .map(x => ({ t: x.textContent.trim(), d: cs(x).display, w: Math.round(x.getBoundingClientRect().width) }));
      const visBtns = [...ops.querySelectorAll('button')]
        .filter(x => x.getClientRects().length).map(x => x.innerText.trim().replace(/\\n/g, ' '));
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        scW: sc.clientWidth, scSW: sc.scrollWidth,
        wrapL: Math.round(wrap.getBoundingClientRect().left),
        wrapR: Math.round(wrap.getBoundingClientRect().right),
        treeVis: cs(tree).visibility, treeDisp: cs(tree).display,
        treeL: Math.round(tree.getBoundingClientRect().left),
        treeR: Math.round(tree.getBoundingClientRect().right),
        treeW: Math.round(tree.getBoundingClientRect().width),
        toggleDisp: cs(q('#fsTreeToggle')).display,
        expanded: q('#fsTreeToggle').getAttribute('aria-expanded'),
        tableDisp: cs(tr).display,
        theadDisp: cs(q('#v-docs .table thead')).display,
        metaDisp: cs(q('#v-docs .doc-meta')).display,
        tableL: Math.round(tr.getBoundingClientRect().left),
        tableR: Math.round(tr.getBoundingClientRect().right),
        mainH: Math.round(main.getBoundingClientRect().height),
        tableH: Math.round(sc.getBoundingClientRect().height),
        opsW: Math.round(ops.getBoundingClientRect().width), opsSW: ops.scrollWidth,
        opsH: Math.round(ops.getBoundingClientRect().height),
        toolsH: Math.round(tools.getBoundingClientRect().height),
        masks: cs(q('#fsTreeMask')).opacity,
        rows: q('#fsBody') ? q('#fsBody').children.length : 0,
        ths, visBtns,
        treeNodes: q('#fsTree').querySelectorAll('.fs-node').length,
        crumb: q('#fsCrumb') ? q('#fsCrumb').innerText.replace(/\\n/g, '/') : '',
        destText: q('#fsDest') ? q('#fsDest').innerText.replace(/\\n/g, ' ') : '',
        destPath: q('#upTargetPath') ? q('#upTargetPath').innerText.trim() : '',
        selbar: (() => { const b = q('#fsSelBar'); if (!b) return null; const r = b.getBoundingClientRect();
          return { d: cs(b).display, text: b.innerText.replace(/\\n/g, ' '),
            btns: [...b.querySelectorAll('button')].map(x => ({ t: x.innerText.trim(),
              r: Math.round(x.getBoundingClientRect().right), l: Math.round(x.getBoundingClientRect().left) })) }; })(),
      };
    }""")


def open_tree(pg) -> None:
    pg.locator('#fsTreeToggle').click()
    pg.wait_for_timeout(380)


def chooser_id(pg, selector: str) -> str:
    try:
        with pg.expect_file_chooser(timeout=3000) as fc:
            pg.locator(selector).click()
        return fc.value.element.get_attribute('id') or ''
    except Exception:
        return ''


def last_segment(path: str) -> str:
    return path.rsplit('/', 1)[-1]


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面：目录树常驻，六列一次看全 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = ctx.new_page()
        errs: list[str] = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_docs(pg)
        m = metrics(pg)
        check('1440 文档列表已加载', m['rows'] > 3, str(m['rows']))
        check('1440 目录树常驻', m['treeDisp'] == 'flex' and m['treeVis'] == 'visible' and m['treeW'] > 200, str(m['treeW']))
        check('1440 表格不横向滚动', m['scSW'] <= m['scW'] + 1, f"{m['scSW']} > {m['scW']}")
        headers = [x['t'] for x in m['ths'] if x['d'] != 'none']
        check('1440 名称/大小/状态/时间/操作可见', headers == ['', '名称', '大小', '入库状态', '更新时间', '操作'], str(headers))
        check('1440 主操作与常用操作可见', all(any(v.startswith(x) for v in m['visBtns']) for x in ['添加文件', '上传', '新建文件夹', '查重', '更新知识库', '已下架']), str(m['visBtns']))
        check('1440 文档操作使用统一线性 SVG', info(pg, "() => { const b=[...document.querySelectorAll('#v-docs .fs-ops button')].filter(x=>x.getClientRects().length); return b.length>0 && b.every(x=>!!x.querySelector('.ui-ic use')); }"))
        check('1440 上传目标清楚可见', ('上传到' in m['destText']) and ('更改上传文件夹' in m['destText']) and bool(m['destPath']), str(m['destText']))
        pg.locator('#fsDest button').first.click()
        pg.wait_for_timeout(420)
        check('1440 可以更改上传目标', pg.locator('#modalTitle').inner_text() == '选择上传目标文件夹', pg.locator('#modalTitle').inner_text())
        pickers = pg.locator('.fs-pick-row:not(.up)')
        if pickers.count():
            picked = pickers.first.locator('.nm').inner_text().strip()
            pickers.first.click()
            pg.wait_for_timeout(420)
            shown = pg.inner_text('.fs-pick-now .p').strip()
            check('1440 上传目标中文名不变成编码', shown == picked, shown)
            pg.locator('#modalFt button.primary').click()
            pg.wait_for_timeout(420)
            check('1440 上传目标切换成功', pg.inner_text('#upTargetPath') == picked and pg.inner_text('#upTargetTag') == '已指定', pg.inner_text('#upTargetPath'))
            pg.locator('#upTargetReset').click()
            pg.wait_for_timeout(300)
            check('1440 可回到跟随当前目录', pg.inner_text('#upTargetTag') == '当前目录', pg.inner_text('#upTargetTag'))
        else:
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(250)
        check('1440 没勾选时移动/删除不占操作条', not any(x in m['visBtns'] for x in ['移动', '删除']), str(m['visBtns']))
        pg.locator('#fsBody input[data-fssel]').first.click()
        pg.wait_for_timeout(350)
        sb = metrics(pg)['visBtns']
        check('1440 勾选后移动/删除出现', any('移动' in x for x in sb) and any(x.startswith('删除') for x in sb), str(sb))
        pg.locator('#fsBody input[data-fssel]').first.click()
        pg.wait_for_timeout(250)
        check('1440 取消勾选后批量操作收起', not any(x in metrics(pg)['visBtns'] for x in ['移动', '删除']), str(metrics(pg)['visBtns']))
        check('1440 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1440 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 1024 平板：目录进抽屉；Esc、遮罩、选目录都能收起 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_docs(pg)
        m = metrics(pg)
        check('1024 目录树默认收起', m['treeVis'] == 'hidden', str(m['treeVis']))
        check('1024 目录按钮出现', m['toggleDisp'] != 'none' and m['expanded'] == 'false', f"{m['toggleDisp']} {m['expanded']}")
        check('1024 表格不横向滚动', m['scSW'] <= m['scW'] + 1, f"{m['scSW']} > {m['scW']}")
        open_tree(pg)
        m = metrics(pg)
        check('1024 目录抽屉打开且不出内容区', m['treeVis'] == 'visible' and m['treeL'] >= m['wrapL'] - 1 and m['treeR'] <= m['wrapR'] + 1 and float(m['masks']) > .5,
              f"{m['treeVis']} {m['treeL']}..{m['treeR']} wrap {m['wrapL']}..{m['wrapR']} mask={m['masks']}")
        check('1024 抽屉内有目录树节点', m['treeNodes'] > 3, str(m['treeNodes']))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(350)
        m = metrics(pg)
        check('1024 Esc 收起目录抽屉', m['treeVis'] == 'hidden' and m['expanded'] == 'false', f"{m['treeVis']} {m['expanded']}")
        open_tree(pg)
        # 选一个非根目录：应跳转并收起抽屉
        node = pg.locator('#fsTree .fs-node:not(.root)').first
        ok_node = node.count() > 0
        path = node.get_attribute('data-p') if ok_node else ''
        if ok_node:
            node.click()
            pg.wait_for_timeout(800)
        m = metrics(pg)
        check('1024 选目录后抽屉收起', not ok_node or (m['treeVis'] == 'hidden' and m['expanded'] == 'false'), f"{m['treeVis']} {m['expanded']}")
        check('1024 选目录后路径已切换', not ok_node or last_segment(path) in m['crumb'], f"{path} / {m['crumb']}")
        open_tree(pg)
        pg.locator('#fsTreeMask').click(position={'x': 850, 'y': 200})
        pg.wait_for_timeout(350)
        m = metrics(pg)
        check('1024 遮罩收起目录抽屉', m['treeVis'] == 'hidden', m['treeVis'])
        check('1024 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('1024 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 390 手机：卡片列表、操作可达、勾选后批量条出现 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_docs(pg)
        m = metrics(pg)
        check('390 目录树默认收起', m['treeVis'] == 'hidden' and m['expanded'] == 'false', f"{m['treeVis']} {m['expanded']}")
        check('390 列表改成卡片', m['tableDisp'] == 'block' and m['theadDisp'] == 'none', f"{m['tableDisp']} {m['theadDisp']}")
        check('390 卡片显示元信息', m['metaDisp'] == 'block', m['metaDisp'])
        check('390 操作条不横向滚动', m['opsSW'] <= m['opsW'] + 1, f"{m['opsSW']} > {m['opsW']}")
        check('390 列表有保底高度', m['tableH'] >= 250, str(m['tableH']))
        check('390 上传/查重/更新/已下架可见', all(any(v.startswith(x) for v in m['visBtns']) for x in ['添加文件', '上传文件夹', '新建文件夹', '查重', '更新知识库', '已下架']), str(m['visBtns']))
        check('390 移动/删除不再占操作条', not any(x in m['visBtns'] for x in ['移动', '删除']), str(m['visBtns']))
        check('390 添加文件能唤起文件选择', chooser_id(pg, '#v-docs button[onclick="fsPickFiles()"]') == 'fsFileInput')
        check('390 上传文件夹能唤起目录选择', chooser_id(pg, '#v-docs button[onclick="fsPickFolder()"]') == 'fsDirInput')
        check('390 上传目标可见且可改', ('上传到' in m['destText']) and bool(m['destPath']), str(m['destText']))
        open_tree(pg)
        m = metrics(pg)
        check('390 目录抽屉打开', m['treeVis'] == 'visible' and m['treeL'] >= m['wrapL'] - 1 and m['treeR'] <= m['wrapR'] + 1, f"{m['treeL']}..{m['treeR']} wrap {m['wrapL']}..{m['wrapR']}")
        pg.locator('#fsTree .fs-node:not(.root)').first.click()
        pg.wait_for_timeout(800)
        m = metrics(pg)
        check('390 选目录后抽屉收起', m['treeVis'] == 'hidden', m['treeVis'])
        # 勾选一行 -> 批量条（移动/查重/删除）出现且都在视口内
        pg.locator('#fsBody input[data-fssel]').first.click()
        pg.wait_for_timeout(350)
        m = metrics(pg)
        sb = m['selbar'] or {}
        check('390 勾选后出现批量条', sb.get('d') == 'flex' and '已选' in sb.get('text', ''), str(sb))
        check('390 批量条按钮都在视口内', bool(sb.get('btns')) and all(b['r'] <= 390 for b in sb.get('btns', [])), str(sb.get('btns')))
        # 取消勾选，避免留下选中状态
        pg.locator('#fsBody input[data-fssel]').first.click()
        pg.wait_for_timeout(200)
        check('390 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('390 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        # ---------- 320 极限宽度：不横滚，列表仍有高度 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 568})
        pg = ctx.new_page()
        errs = []
        pg.on('console', lambda m: errs.append(m.text[:160]) if m.type == 'error' else None)
        pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:160]))
        wait_docs(pg)
        m = metrics(pg)
        check('320 无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('320 操作条不横向滚动', m['opsSW'] <= m['opsW'] + 1, f"{m['opsSW']} > {m['opsW']}")
        check('320 列表仍有高度', m['tableH'] > 100, str(m['tableH']))
        check('320 目录按钮可见', m['toggleDisp'] != 'none' and m['expanded'] == 'false', f"{m['toggleDisp']} {m['expanded']}")
        check('320 控制台无报错', not errs, str(errs[:3]))
        ctx.close()

        browser.close()

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        print('== DOCS: FAIL ==')
        return 1
    print('== DOCS: OK ==')
    return 0


if __name__ == '__main__':
    sys.exit(main())
