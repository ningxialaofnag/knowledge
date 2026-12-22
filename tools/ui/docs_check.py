#!/usr/bin/env python3
"""P8 文档管理断言：文章管理/目录管理/上传文章三个入口严格分开、桌面全列不横滚、手机卡片可达；
WPS文档入口只在后台启用 WPS 云文档同步后出现，位置在目录管理与上传文章之间。

用法:
    ./venv/bin/python tools/ui/docs_check.py
前置: 知识中枢开发/测试实例在 KB_WEB_BASE 上跑着（默认 127.0.0.1:8765）。
只读检查，不创建/删除/上传任何文件。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []
PAGE_ERRORS: list[str] = []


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


def wps_enabled() -> bool:
    try:
        with urllib.request.urlopen(BASE + '/api/wps/status', timeout=10) as r:
            data = json.loads(r.read().decode('utf-8'))
        return bool((data.get('config') or {}).get('enabled'))
    except Exception:
        return False


def open_wps(pg) -> None:
    if pg.locator('#docsPaneWps').get_attribute('hidden') is not None:
        pg.locator('#docsTabWps').click()
        pg.wait_for_timeout(700)
    try:
        pg.wait_for_function(
            "() => !document.querySelector('#wpsDocBody .loading') || document.querySelectorAll('#wpsDocBody tr').length > 0",
            timeout=15000,
        )
    except Exception:
        pass


def open_docs(pg) -> None:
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
    # WPS文档入口是异步读后台开关后显示/隐藏的；等它稳定下来再断言，避免竞态。
    try:
        want = wps_enabled()
        pg.wait_for_function(
            "(want) => { const t = document.querySelector('#docsTabWps');"
            " return t && (t.hidden === !want); }",
            arg=want, timeout=15000,
        )
    except Exception:
        pass


def open_dirs(pg) -> None:
    if pg.locator('#docsPaneDirs').get_attribute('hidden') is not None:
        pg.locator('#docsTabDirs').click()
        pg.wait_for_timeout(700)
    try:
        pg.wait_for_function(
            "() => document.querySelectorAll('#dirBody tr').length > 0"
            " && !document.querySelector('#dirBody .loading')",
            timeout=15000,
        )
    except Exception:
        pass


def open_files(pg) -> None:
    if pg.locator('#docsPaneFiles').get_attribute('hidden') is not None:
        pg.locator('#docsTabFiles').click()
        pg.wait_for_timeout(500)


def open_upload(pg) -> None:
    if pg.locator('#docsPaneUpload').get_attribute('hidden') is not None:
        pg.locator('#docsTabUpload').click()
        pg.wait_for_timeout(600)


def article_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const body = q('#fsBody');
      const rows = [...body.querySelectorAll('tr')];
      const real = rows.filter(r => r.querySelector('td'));
      const first = real[0];
      const sc = q('#docsPaneFiles .table-scroll');
      const tbl = q('#docsPaneFiles table');
      const ths = [...document.querySelectorAll('#docsPaneFiles thead th')]
        .filter(x => getComputedStyle(x).display !== 'none');
      const lastTh = ths[ths.length - 1];
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        rows: real.length,
        scW: sc ? sc.clientWidth : 0, scSW: sc ? sc.scrollWidth : 0,
        tableDisp: first ? cs(first.parentElement).display : '',
        theadDisp: cs(q('#docsPaneFiles .table thead')).display,
        metaDisp: first && first.querySelector('.doc-meta') ? cs(first.querySelector('.doc-meta')).display : '',
        ops: first ? [...first.querySelectorAll('td:last-child .btn')].map(x => x.innerText.trim()) : [],
        text: body ? body.innerText.slice(0, 200) : '',
        tabs: [...document.querySelectorAll('.docs-tab')].filter(x => !x.hidden && x.getClientRects().length).map(x => x.querySelector('b').innerText.trim()),
        wpsTabHidden: q('#docsTabWps') ? q('#docsTabWps').hidden : null,
        active: q('.docs-pane.active') ? q('.docs-pane.active').id : '',
        target: q('#upTargetPath') ? q('#upTargetPath').innerText.trim() : '',
        targetTag: q('#upTargetTag') ? cs(q('#upTargetTag')).display !== 'none' : false,
        scope: q('#fileScopeLabel') ? q('#fileScopeLabel').innerText.trim() : '',
        actions: [...document.querySelectorAll('#docsPaneFiles .fs-ops .btn')]
          .filter(x => x.getClientRects().length).map(x => x.innerText.trim().replace(/\\n/g, ' ')),
        search: !!q('#docQ'),
        hasUpload: !!(q('#docsPaneFiles #fsDest') || q('#docsPaneFiles button[onclick="fsPickFiles()"]') || q('#docsPaneFiles button[onclick="fsPickFolder()"]')),
        tableFill: lastTh && tbl ? Math.round(tbl.getBoundingClientRect().right - lastTh.getBoundingClientRect().right) : 0,
      };
    }""")


def layout_metrics(pg) -> dict:
    """文章列表是否吃满视口、行高是否被隐藏列撑大（2026-12-23 S-465）。"""
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const c = q('#contentArea');
      const card = q('#filesWrap .fs-main');
      const sc = q('#docsPaneFiles .table-scroll');
      if (!c || !card || !sc) return {ok: false};
      const cr = c.getBoundingClientRect(), br = card.getBoundingClientRect(), sr = sc.getBoundingClientRect();
      const rows = [...document.querySelectorAll('#fsBody tr')];
      return {
        ok: true,
        docClient: c.clientHeight,
        docScroll: c.scrollHeight,
        gap: Math.round(cr.bottom - br.bottom),
        headH: Math.round(q('#v-docs .page-head').getBoundingClientRect().height),
        rowH: rows[0] ? Math.round(rows[0].getBoundingClientRect().height) : 0,
        visibleRows: rows.filter(r => {
          const b = r.getBoundingClientRect();
          return b.bottom > sr.top && b.top < sr.bottom;
        }).length,
      };
    }""")


def dir_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const sc = q('#docsPaneDirs .table-scroll');
      const rows = [...document.querySelectorAll('#dirBody tr')].filter(r => r.querySelector('td'));
      const first = rows[0];
      const tree = q('#dirWrap .fs-tree');
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        rows: rows.length,
        scW: sc ? sc.clientWidth : 0, scSW: sc ? sc.scrollWidth : 0,
        treeDisp: tree ? cs(tree).display : '',
        treeVis: tree ? cs(tree).visibility : '',
        treeExpanded: q('#fsTreeToggle') ? q('#fsTreeToggle').getAttribute('aria-expanded') : '',
        treeNodes: q('#fsTree') ? q('#fsTree').querySelectorAll('.fs-node').length : 0,
        crumb: q('#fsCrumb') ? q('#fsCrumb').innerText.replace(/\\n/g, '/') : '',
        headings: [...document.querySelectorAll('#docsPaneDirs .docs-dir-table thead th')]
          .map(x => x.innerText.trim()).filter(Boolean),
        ops: first ? [...first.querySelectorAll('td:last-child .btn')].map(x => x.innerText.trim()) : [],
        active: q('.docs-pane.active') ? q('.docs-pane.active').id : '',
        tableDisp: first ? cs(first.parentElement).display : '',
      };
    }""")


def upload_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        active: q('.docs-pane.active') ? q('.docs-pane.active').id : '',
        tabs: [...document.querySelectorAll('.docs-tab b')].map(x => x.innerText.trim()),
        activeTab: q('.docs-tab.active') ? q('.docs-tab.active').dataset.docsTab : '',
        target: q('#upTargetPath') ? q('#upTargetPath').innerText.trim() : '',
        targetTag: q('#upTargetTag') ? cs(q('#upTargetTag')).display !== 'none' : false,
        actions: [...document.querySelectorAll('#docsPaneUpload .up-actions .btn')]
          .filter(x => x.getClientRects().length).map(x => x.innerText.trim()),
        hero: q('#docsPaneUpload .up-hero h3') ? q('#docsPaneUpload .up-hero h3').innerText.trim() : '',
        tabTarget: q('#docsTabUploadN') ? q('#docsTabUploadN').innerText.trim() : '',
        hasDrop: !!q('#docsPaneUpload #fsDrop'),
        filesHidden: q('#docsPaneFiles') ? q('#docsPaneFiles').hidden : null,
        dirsHidden: q('#docsPaneDirs') ? q('#docsPaneDirs').hidden : null,
      };
    }""")


def wps_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const body = q('#wpsDocBody');
      const rows = body ? [...body.querySelectorAll('tr')].filter(r => r.querySelector('td')) : [];
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        active: q('.docs-pane.active') ? q('.docs-pane.active').id : '',
        tabs: [...document.querySelectorAll('.docs-tab')].filter(x => !x.hidden && x.getClientRects().length).map(x => x.querySelector('b').innerText.trim()),
        state: q('#wpsTabState') ? q('#wpsTabState').innerText.trim() : '',
        meta: q('#wpsTabMeta') ? q('#wpsTabMeta').innerText.trim() : '',
        dir: q('#wpsTargetDir') ? q('#wpsTargetDir').innerText.trim() : '',
        rows: rows.length,
        text: body ? body.innerText.slice(0, 200) : '',
        actions: [...document.querySelectorAll('#docsPaneWps .wps-head-acts .btn')].map(x => x.innerText.trim()),
        search: !!q('#wpsDocQ'),
        filesHidden: q('#docsPaneFiles') ? q('#docsPaneFiles').hidden : null,
        dirsHidden: q('#docsPaneDirs') ? q('#docsPaneDirs').hidden : null,
        tableDisp: rows[0] ? cs(rows[0].parentElement).display : '',
        theadDisp: cs(q('#docsPaneWps .table thead')).display,
      };
    }""")


def chooser_id(pg, selector: str) -> str:
    try:
        with pg.expect_file_chooser(timeout=3000) as fc:
            pg.locator(selector).click()
        return fc.value.element.get_attribute('id') or ''
    except Exception:
        return ''


def check_console(pg, label: str) -> None:
    check(f'{label} 控制台无报错', not PAGE_ERRORS, str(PAGE_ERRORS[:3]))


def new_page(ctx):
    global PAGE_ERRORS
    PAGE_ERRORS = []
    pg = ctx.new_page()
    pg.on('console', lambda m: PAGE_ERRORS.append(m.text[:160]) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: PAGE_ERRORS.append('PAGEERROR ' + str(e)[:160]))
    return pg


def main() -> int:
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox', '--disable-dev-shm-usage'])

        # ---------- 1440 桌面：三个入口清楚，文章/目录表格都不横滚 ----------
        ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
        pg = new_page(ctx)
        open_docs(pg)
        m = article_metrics(pg)
        wps_on = wps_enabled()
        want_tabs = ['文章管理', '目录管理'] + (['WPS文档'] if wps_on else []) + ['上传文章']
        check('1440 文章管理为默认分区', m['active'] == 'docsPaneFiles' and m['tabs'] == want_tabs, str(m['tabs']))
        check('1440 WPS文档入口随后台启用开关显示', m['wpsTabHidden'] == (not wps_on), f"hidden={m['wpsTabHidden']} enabled={wps_on}")
        check('1440 文章表格不横向滚动', m['scSW'] <= m['scW'] + 1 and m['docOverflow'] <= 0, f"{m['scSW']}>{m['scW']} doc={m['docOverflow']}")
        check('1440 文章表占满列宽', abs(m['tableFill']) <= 2, str(m['tableFill']))
        f = layout_metrics(pg)
        check('1440 文章内容框到底', f['ok'] and 8 <= f['gap'] <= 30 and f['docScroll'] <= f['docClient'] + 2,
              f"gap={f.get('gap')} scroll={f.get('docScroll')}/{f.get('docClient')}")
        check('1440 文章列表行高不被隐藏列撑大', f['rowH'] <= 70, str(f.get('rowH')))
        check('1440 首屏文章行数不少于5', f['visibleRows'] >= 5, str(f.get('visibleRows')))
        check('1440 文章行内操作可见', {'改名', '删除'}.issubset(set(m['ops'])), str(m['ops']))
        check('1440 文章管理页只做文章操作', all(any(v.startswith(x) for v in m['actions']) for x in ['查重', '更新知识库', '已下架']) and not m['hasUpload'], str(m['actions']))
        check('1440 文章区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check_console(pg, '1440 文章')

        open_upload(pg)
        u = upload_metrics(pg)
        check('1440 上传文章为独立分区', u['active'] == 'docsPaneUpload' and u['activeTab'] == 'upload' and u['filesHidden'] and u['dirsHidden'], f"{u['active']} {u['activeTab']} filesHidden={u['filesHidden']} dirsHidden={u['dirsHidden']}")
        check('1440 上传页目标入口可见', bool(u['target']) and u['target'] != '—' and not u['targetTag'], f"{u['target']} tag={u['targetTag']}")
        check('1440 上传页提供选文件与上传文件夹', all(any(x in v for v in u['actions']) for x in ['选择文件', '上传整个文件夹']), str(u['actions']))
        check('1440 上传页有拖拽区', u['hasDrop'], str(u['hasDrop']))
        pg.locator('#fsDest button', has_text='更改上传文件夹').click()
        pg.wait_for_timeout(450)
        check('1440 上传目标弹窗可打开', pg.locator('#modalTitle').inner_text() == '选择上传目标文件夹', pg.locator('#modalTitle').inner_text())
        pickers = pg.locator('.fs-pick-row:not(.up)')
        if pickers.count():
            picked = pickers.first.locator('.nm').inner_text().strip()
            pickers.first.click()
            pg.wait_for_timeout(350)
            shown = pg.inner_text('.fs-pick-now .p').strip()
            check('1440 上传目标中文名不变成编码', shown == picked, shown)
            pg.locator('#modalFt button.primary').click()
            pg.wait_for_timeout(400)
            check('1440 上传目标切换成功', pg.inner_text('#upTargetPath') == picked and pg.inner_text('#upTargetTag') == '已指定' and pg.inner_text('#docsTabUploadN') == picked, f"{pg.inner_text('#upTargetPath')} / {pg.inner_text('#docsTabUploadN')}")
            pg.locator('#upTargetReset').click()
            pg.wait_for_timeout(350)
            check('1440 可回到文档库目标', pg.inner_text('#upTargetPath') == '文档库' and not pg.locator('#upTargetTag').is_visible(), pg.inner_text('#upTargetPath'))

            # 远程慢网：点进子目录后立刻确认，旧列表请求返回时不能把弹窗再顶开（S-447）
            pg.locator('#fsDest button', has_text='更改上传文件夹').click()
            pg.wait_for_timeout(450)
            pickers = pg.locator('.fs-pick-row:not(.up)')
            if pickers.count():
                picked2 = pickers.first.locator('.nm').inner_text().strip()
                cdp = pg.context.new_cdp_session(pg)
                cdp.send('Network.enable')
                cdp.send('Network.emulateNetworkConditions', {
                    'offline': False, 'latency': 1800,
                    'downloadThroughput': 5 * 1024 * 1024,
                    'uploadThroughput': 2 * 1024 * 1024,
                })
                try:
                    pickers.first.click()
                    pg.wait_for_timeout(100)
                    shown2 = pg.inner_text('.fs-pick-now .p').strip()
                    check('1440 慢网选择目标立即显示中文名', shown2 == picked2, shown2)
                    pg.locator('#modalFt button.primary').click()
                    pg.wait_for_timeout(2600)
                    modal_open = pg.locator('#modalMask').evaluate("e=>e.classList.contains('show')")
                    target_now = pg.inner_text('#upTargetPath').strip()
                    check('1440 慢网确认后弹窗不重开', not modal_open, f'modal={modal_open}')
                    check('1440 慢网目标仍为所选中文目录', target_now == picked2, target_now)
                finally:
                    cdp.send('Network.emulateNetworkConditions', {
                        'offline': False, 'latency': 0,
                        'downloadThroughput': -1, 'uploadThroughput': -1,
                    })
                    if pg.locator('#modalMask').evaluate("e=>e.classList.contains('show')"):
                        pg.keyboard.press('Escape')
                        pg.wait_for_timeout(250)
                    if pg.locator('#upTargetReset').is_visible():
                        pg.locator('#upTargetReset').click()
                        pg.wait_for_timeout(300)
        else:
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(250)
        check('1440 上传页无横向溢出', u['docOverflow'] <= 0, str(u['docOverflow']))
        check_console(pg, '1440 上传')

        # 来源面板的添加按钮也必须可用（这几个函数在旧页没有挂到 window 上）
        pg.locator('#dsPanel button', has_text='添加 NAS 目录').click()
        pg.wait_for_timeout(400)
        check('1440 NAS 目录添加弹窗可打开', pg.locator('#modalTitle').inner_text() == '添加 NAS 目录', pg.locator('#modalTitle').inner_text())
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(300)
        pg.locator('#arPanel button', has_text='添加文件夹').click()
        pg.wait_for_timeout(400)
        check('1440 对话助手资料文件夹添加弹窗可打开', pg.locator('#modalTitle').inner_text() == '添加对话助手资料文件夹', pg.locator('#modalTitle').inner_text())
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(300)

        if wps_on:
            pg.locator('#docsTabWps').click()
            pg.wait_for_timeout(900)
            w = wps_metrics(pg)
            check('1440 WPS文档为独立分区', w['active'] == 'docsPaneWps' and w['filesHidden'] and w['dirsHidden'], f"{w['active']} filesHidden={w['filesHidden']} dirsHidden={w['dirsHidden']}")
            check('1440 WPS文档列同步目录的文档', w['dir'] == 'WPSDCS' and w['rows'] > 0, f"{w['dir']} rows={w['rows']}")
            check('1440 WPS文档显示同步状态与入口', bool(w['state']) and all(any(x in v for v in w['actions']) for x in ['立即同步', 'WPS同步设置', '使用说明']), f"{w['state']} {w['actions']}")
            check('1440 WPS文档支持搜索', w['search'], str(w['search']))
            check('1440 WPS文档区无横向溢出', w['docOverflow'] <= 0, str(w['docOverflow']))
            check_console(pg, '1440 WPS文档')
        else:
            check('1440 WPS文档入口在未启用时隐藏', pg.locator('#docsTabWps').is_hidden(), 'not hidden')

        # 慢网移动目录：加载期间禁止确认，避免把文章移到上一个目录（S-447）
        pg.locator('#docsTabFiles').click()
        pg.wait_for_timeout(500)
        cb = pg.locator('#fsBody input[data-filesel]').first
        cb.check()
        pg.wait_for_timeout(300)
        pg.locator('#docsPaneFiles .fs-ops button', has_text='移动').first.click()
        pg.wait_for_selector('#modalMask.show', timeout=10000)
        pg.wait_for_timeout(300)
        cdp = None
        try:
            rows = pg.locator('#modalBody div[onclick*="fsMovePicker"]')
            if rows.count():
                cdp = pg.context.new_cdp_session(pg)
                cdp.send('Network.enable')
                cdp.send('Network.emulateNetworkConditions', {
                    'offline': False, 'latency': 1800,
                    'downloadThroughput': 5 * 1024 * 1024,
                    'uploadThroughput': 2 * 1024 * 1024,
                })
                rows.first.click()
                pg.wait_for_timeout(100)
                btn = pg.locator('#modalFt button.primary')
                check('1440 慢网移动加载时禁用确认', btn.is_disabled() and btn.inner_text().strip() == '加载中…',
                      f"disabled={btn.is_disabled()} text={btn.inner_text().strip()}")
                pg.wait_for_timeout(2200)
                check('1440 慢网移动加载后可确认', not btn.is_disabled() and btn.inner_text().strip() == '移到这里',
                      f"disabled={btn.is_disabled()} text={btn.inner_text().strip()}")
        finally:
            if cdp:
                cdp.send('Network.emulateNetworkConditions', {
                    'offline': False, 'latency': 0,
                    'downloadThroughput': -1, 'uploadThroughput': -1,
                })
            if pg.locator('#modalMask').evaluate("e=>e.classList.contains('show')"):
                pg.keyboard.press('Escape')
                pg.wait_for_timeout(300)
            if cb.is_checked():
                cb.uncheck()
                pg.wait_for_timeout(300)

        open_dirs(pg)
        m = dir_metrics(pg)
        check('1440 目录管理可切换', m['active'] == 'docsPaneDirs', m['active'])
        check('1440 目录树常驻', m['treeDisp'] == 'flex' and m['treeVis'] == 'visible' and m['treeNodes'] > 0, f"{m['treeDisp']} {m['treeVis']} {m['treeNodes']}")
        check('1440 目录表不横向滚动', m['scSW'] <= m['scW'] + 1 and m['docOverflow'] <= 0, f"{m['scSW']}>{m['scW']}")
        check('1440 目录操作可见', all(x in m['ops'] for x in ['进入', '文章', '改名', '移动', '删除']), str(m['ops']))
        check('1440 目录表头正确', m['headings'] == ['目录', '文章数', '子目录', '操作'], str(m['headings']))
        check('1440 目录管理不混入上传按钮', pg.locator('#docsPaneDirs button', has_text='上传').count() == 0)
        check_console(pg, '1440 目录')

        # 从目录行“文章”跳到文章管理：只显示该目录范围，再清回全部文章
        row_btn = pg.locator('#dirBody button[data-fsact="articles"]').first
        if row_btn.count():
            dir_path = row_btn.get_attribute('data-p') or ''
            row_btn.click()
            try:
                pg.wait_for_function(
                    "() => document.querySelectorAll('#fsBody tr').length > 3"
                    " && !document.querySelector('#fsBody .loading')",
                    timeout=20000,
                )
            except Exception:
                pass
            pg.wait_for_timeout(400)
            m2 = article_metrics(pg)
            check('1440 目录可跳到文章筛选', m2['active'] == 'docsPaneFiles' and dir_path in m2['scope'], f"{m2['active']} / {m2['scope']} / {dir_path}")
            pg.locator('#fileScopeClear').click()
            try:
                pg.wait_for_function("() => document.querySelector('#fileScopeLabel')?.innerText.trim() === '全部文章'", timeout=15000)
            except Exception:
                pass
            pg.wait_for_timeout(300)
            check('1440 看全部可清除目录范围', pg.inner_text('#fileScopeLabel') == '全部文章', pg.inner_text('#fileScopeLabel'))
        ctx.close()

        # ---------- 1024 平板：三个入口都不横滚，目录树进抽屉仍可打开和收起 ----------
        ctx = browser.new_context(viewport={'width': 1024, 'height': 768})
        pg = new_page(ctx)
        open_docs(pg)
        check('1024 文章区无横向溢出', article_metrics(pg)['docOverflow'] <= 0, str(article_metrics(pg)['docOverflow']))
        check('1024 文章表占满列宽', abs(article_metrics(pg)['tableFill']) <= 2, str(article_metrics(pg)['tableFill']))
        f = layout_metrics(pg)
        check('1024 文章内容框到底', f['ok'] and 8 <= f['gap'] <= 30 and f['docScroll'] <= f['docClient'] + 2,
              f"gap={f.get('gap')} scroll={f.get('docScroll')}/{f.get('docClient')}")
        check('1024 文章列表行高不被隐藏列撑大', f['rowH'] <= 70, str(f.get('rowH')))
        check('1024 首屏文章行数不少于3', f['visibleRows'] >= 3, str(f.get('visibleRows')))
        open_upload(pg)
        u = upload_metrics(pg)
        check('1024 上传文章可切换且无横向溢出', u['active'] == 'docsPaneUpload' and u['docOverflow'] <= 0, f"{u['active']} {u['docOverflow']}")
        open_dirs(pg)
        m = dir_metrics(pg)
        check('1024 目录树默认收起', m['treeVis'] == 'hidden' and m['treeExpanded'] == 'false', f"{m['treeVis']} {m['treeExpanded']}")
        check('1024 目录表不横向滚动', m['scSW'] <= m['scW'] + 1, f"{m['scSW']}>{m['scW']}")
        if m['treeDisp'] != 'none':
            pg.locator('#fsTreeToggle').click()
            pg.wait_for_timeout(400)
            m2 = dir_metrics(pg)
            check('1024 目录抽屉打开', m2['treeVis'] == 'visible' and m2['treeExpanded'] == 'true', f"{m2['treeVis']} {m2['treeExpanded']}")
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(350)
            m3 = dir_metrics(pg)
            check('1024 Esc 收起目录抽屉', m3['treeVis'] == 'hidden' and m3['treeExpanded'] == 'false', f"{m3['treeVis']} {m3['treeExpanded']}")
        check('1024 目录区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check_console(pg, '1024')
        ctx.close()

        # ---------- 390 手机：文章卡片、目录卡片、操作可达、两分区都不横滚 ----------
        ctx = browser.new_context(viewport={'width': 390, 'height': 844})
        pg = new_page(ctx)
        open_docs(pg)
        m = article_metrics(pg)
        check('390 文章管理为默认分区', m['active'] == 'docsPaneFiles', m['active'])
        check('390 文章表格改成卡片', m['tableDisp'] == 'block' and m['theadDisp'] == 'none', f"{m['tableDisp']} {m['theadDisp']}")
        check('390 文章卡片显示元信息', m['metaDisp'] == 'block', m['metaDisp'])
        check('390 文章行内操作可见', '改名' in m['ops'] and '删除' in m['ops'], str(m['ops']))
        check('390 文章主操作只做文章管理', all(any(v.startswith(x) for v in m['actions']) for x in ['查重', '更新知识库', '已下架']) and not m['hasUpload'], str(m['actions']))
        check('390 文章区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('390 搜索入口可见', m['search'])
        open_upload(pg)
        u = upload_metrics(pg)
        check('390 上传文章为独立分区', u['active'] == 'docsPaneUpload' and u['filesHidden'] and u['dirsHidden'], f"{u['active']}")
        check('390 上传页目标与按钮可见', bool(u['target']) and all(any(x in v for v in u['actions']) for x in ['选择文件', '上传整个文件夹']), f"{u['target']} {u['actions']}")
        check('390 上传能唤起文件选择', chooser_id(pg, '#docsPaneUpload button[onclick="fsPickFiles()"]') == 'fsFileInput')
        check('390 上传能唤起目录选择', chooser_id(pg, '#docsPaneUpload button[onclick="fsPickFolder()"]') == 'fsDirInput')
        check('390 上传区无横向溢出', u['docOverflow'] <= 0 and u['hasDrop'], f"{u['docOverflow']} drop={u['hasDrop']}")
        open_dirs(pg)
        m = dir_metrics(pg)
        check('390 目录表改成卡片', m['tableDisp'] == 'block', m['tableDisp'])
        check('390 目录行内操作可见', all(x in m['ops'] for x in ['进入', '文章', '改名', '移动', '删除']), str(m['ops']))
        check('390 目录区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check_console(pg, '390')
        ctx.close()

        # ---------- 320 极限宽度：三个入口都不横滚，目录按钮仍可见 ----------
        ctx = browser.new_context(viewport={'width': 320, 'height': 568})
        pg = new_page(ctx)
        open_docs(pg)
        m = article_metrics(pg)
        check('320 文章区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        open_upload(pg)
        u = upload_metrics(pg)
        check('320 上传区无横向溢出', u['docOverflow'] <= 0, str(u['docOverflow']))
        open_dirs(pg)
        m = dir_metrics(pg)
        check('320 目录区无横向溢出', m['docOverflow'] <= 0, str(m['docOverflow']))
        check('320 目录树按钮可见', pg.locator('#fsTreeToggle').is_visible())
        check_console(pg, '320')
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
