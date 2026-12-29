#!/usr/bin/env python3
"""P8 文档管理断言：文章管理/目录管理/外部采集三个入口严格分开、桌面全列不横滚、手机卡片可达；
WPS文档入口只在后台启用 WPS 云文档同步后出现，位置在目录管理与外部采集之间。
外部采集按行业标准/学术文献/法律法规/技术规范四个二级分栏只读查看采集文档与原文；
「上传文章」已从文档管理页签移除（S-736）。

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


def shot(pg, name: str) -> None:
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), 'docs', 'shots', 'ui-audit')
    try:
        os.makedirs(out, exist_ok=True)
        pg.screenshot(path=os.path.join(out, name))
    except Exception:
        pass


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
    # S-740 后文档管理是旧壳内嵌组件（iframe）；直接打开组件页验证同一份页面，
    # 否则顶层页面只有旧壳与 iframe，下面的 #fsBody/#docsPaneFiles 断言全部取不到。
    pg.goto(BASE + '/agent-settings?embed=1&page=docs',
            wait_until='domcontentloaded', timeout=90000)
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


def open_ext(pg) -> None:
    if pg.locator('#docsPaneExt').get_attribute('hidden') is not None:
        pg.locator('#docsTabExt').click()
        pg.wait_for_timeout(600)
    try:
        pg.wait_for_function(
            "() => document.querySelector('#extBody')"
            " && !document.querySelector('#extBody .loading')",
            timeout=15000,
        )
    except Exception:
        pass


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


def ext_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const body = q('#extBody');
      const rows = body ? [...body.querySelectorAll('tr')].filter(r => r.querySelector('td')) : [];
      const first = rows[0];
      const sc = q('#docsPaneExt .table-scroll');
      const sub = q('#docsPaneExt .ext-subtab');
      const tab = q('#docsTabExt');
      const head = q('#docsPaneExt .ext-head');
      const tabs = q('#v-docs .docs-tabs');
      const sb = sub ? sub.getBoundingClientRect() : null;
      const tb = tab ? tab.getBoundingClientRect() : null;
      const hb = head ? head.getBoundingClientRect() : null;
      return {
        docOverflow: document.documentElement.scrollWidth - innerWidth,
        active: q('.docs-pane.active') ? q('.docs-pane.active').id : '',
        activeTab: q('.docs-tab.active') ? q('.docs-tab.active').dataset.docsTab : '',
        subtabs: [...document.querySelectorAll('#docsPaneExt .ext-subtab b')].map(x => x.innerText.trim()),
        activeSub: q('#docsPaneExt .ext-subtab.active') ? q('#docsPaneExt .ext-subtab.active').dataset.extCat : '',
        scope: q('#extScopeLabel') ? q('#extScopeLabel').innerText.trim() : '',
        rows: rows.length,
        firstText: first ? first.innerText.slice(0, 120) : '',
        hasView: !!(first && first.querySelector('[data-extact="view"]')),
        tableDisp: first ? cs(first.parentElement).display : '',
        theadDisp: cs(q('#docsPaneExt .table thead')).display,
        scW: sc ? sc.clientWidth : 0, scSW: sc ? sc.scrollWidth : 0,
        filesHidden: q('#docsPaneFiles') ? q('#docsPaneFiles').hidden : null,
        dirsHidden: q('#docsPaneDirs') ? q('#docsPaneDirs').hidden : null,
        subH: sb ? Math.round(sb.height) : 0,
        tabH: tb ? Math.round(tb.height) : 0,
        joinGap: hb && tb ? Math.round(hb.top - tb.bottom) : null,
        headRadiusTop: head ? cs(head).borderTopLeftRadius : '',
        tabsMarginBottom: tabs ? cs(tabs).marginBottom : '',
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
        want_tabs = ['文章管理', '目录管理'] + (['WPS文档'] if wps_on else []) + ['外部采集']
        check('1440 文章管理为默认分区', m['active'] == 'docsPaneFiles' and m['tabs'] == want_tabs, str(m['tabs']))
        check('1440 上传文章已从文档管理移除', '上传文章' not in m['tabs'] and pg.locator('#docsTabUpload').count() == 0, str(m['tabs']))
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

        open_ext(pg)
        u = ext_metrics(pg)
        check('1440 外部采集为独立分区', u['active'] == 'docsPaneExt' and u['activeTab'] == 'ext' and u['filesHidden'] and u['dirsHidden'], f"{u['active']} {u['activeTab']} filesHidden={u['filesHidden']} dirsHidden={u['dirsHidden']}")
        check('1440 外部采集有四个二级分栏', u['subtabs'] == ['行业标准', '学术文献', '法律法规', '技术规范'], str(u['subtabs']))
        check('1440 外部采集二级按钮比主分区页签矮一截',
              0 < u['subH'] <= 34 and u['subH'] <= u['tabH'] - 12,
              f"sub={u['subH']} tab={u['tabH']}")
        check('1440 外部采集按钮框与外部采集页签连成一体',
              u['joinGap'] is not None and abs(u['joinGap']) <= 1
              and u['headRadiusTop'] == '0px' and u['tabsMarginBottom'] == '0px',
              f"gap={u['joinGap']} radius={u['headRadiusTop']} mb={u['tabsMarginBottom']}")
        check('1440 外部采集默认行业标准', u['activeSub'] == 'std' and u['scope'] == '行业标准', f"{u['activeSub']} {u['scope']}")
        check('1440 外部采集可列出文档并查看原文', u['rows'] > 0 and u['hasView'], f"rows={u['rows']} {u['firstText'][:60]}")
        check('1440 外部采集表不横向滚动', u['scSW'] <= u['scW'] + 1 and u['docOverflow'] <= 0, f"{u['scSW']}>{u['scW']} doc={u['docOverflow']}")
        shot(pg, 'docs-ext-1440.png')
        if u['rows'] > 0 and u['hasView']:
            pg.locator('#extBody [data-extact="view"]').first.click()
            try:
                pg.wait_for_function(
                    "() => { const b = document.querySelector('#modalBody');"
                    " return document.querySelector('#modalMask').classList.contains('show')"
                    " && b && !b.querySelector('.loading'); }",
                    timeout=15000,
                )
            except Exception:
                pass
            pg.wait_for_timeout(300)
            modal_open = pg.locator('#modalMask').evaluate("e=>e.classList.contains('show')")
            body_txt = pg.inner_text('#modalBody') if modal_open else ''
            check('1440 外部采集可打开原文详情', modal_open and ('原文' in body_txt or '来源' in body_txt) and len(body_txt) > 20, body_txt[:80])
            if modal_open:
                shot(pg, 'docs-ext-detail-1440.png')
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(300)
        pg.locator('#docsPaneExt .ext-subtab[data-ext-cat="lit"]').click()
        try:
            pg.wait_for_function(
                "() => { const b = document.querySelector('#extBody');"
                " return b && !b.querySelector('.loading'); }",
                timeout=15000,
            )
        except Exception:
            pass
        pg.wait_for_timeout(300)
        u2 = ext_metrics(pg)
        check('1440 外部采集切到学术文献', u2['activeSub'] == 'lit' and u2['scope'] == '学术文献' and u2['active'] == 'docsPaneExt', f"{u2['activeSub']} {u2['scope']}")
        check('1440 外部采集切换后无横向溢出', u2['docOverflow'] <= 0 and u2['scSW'] <= u2['scW'] + 1, f"{u2['docOverflow']} {u2['scSW']}>{u2['scW']}")
        check_console(pg, '1440 外部采集')
        # 2026-12-29：学术文献默认显示中文标题与中文译述；已全文翻译的可切
        # 中文全文 / 中英对照 / 英文原文。
        if u2['rows'] > 0:
            pg.locator('#extBody [data-extact="view"]').first.click()
            try:
                pg.wait_for_function(
                    "() => { const b = document.querySelector('#modalBody');"
                    " return document.querySelector('#modalMask').classList.contains('show')"
                    " && b && !b.querySelector('.loading'); }",
                    timeout=15000,
                )
            except Exception:
                pass
            pg.wait_for_timeout(300)
            lit_txt = pg.inner_text('#modalBody')
            check('1440 学术文献详情默认显示中文译述或中文全文',
                  ('中文译述' in lit_txt or '中文全文' in lit_txt) and len(lit_txt) > 30,
                  lit_txt[:100])
            tabs = [x.strip() for x in pg.locator('#modalBody .ext-fttab').all_inner_texts()]
            if tabs:
                check('1440 已全文翻译文献提供中文全文/中英对照/英文原文三态',
                      tabs == ['中文全文', '中英对照', '英文原文'], str(tabs))
            shot(pg, 'docs-ext-detail-lit-1440.png')
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(300)

        # 资料目录统一入口：一个弹窗里可选「复制入库」或「只读引用」。
        # 新壳里资料目录已迁到「系统设置 → 资料目录」，文档管理页不再有该入口；仅在旧布局出现时才查。
        if pg.locator('#dsPanel button', has_text='添加资料目录').count():
            pg.locator('#dsPanel button', has_text='添加资料目录').click()
            pg.wait_for_timeout(400)
            check('1440 资料目录添加弹窗可打开', pg.locator('#modalTitle').inner_text() == '添加资料目录', pg.locator('#modalTitle').inner_text())
            check('1440 资料目录有复制入库/只读引用两种用途', pg.locator('#dsKind option').count() == 2, str(pg.locator('#dsKind option').all_inner_texts()))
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
        open_ext(pg)
        u = ext_metrics(pg)
        check('1024 外部采集可切换且无横向溢出', u['active'] == 'docsPaneExt' and u['docOverflow'] <= 0 and u['scSW'] <= u['scW'] + 1, f"{u['active']} {u['docOverflow']} {u['scSW']}>{u['scW']}")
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
        open_ext(pg)
        u = ext_metrics(pg)
        check('390 外部采集为独立分区', u['active'] == 'docsPaneExt' and u['filesHidden'] and u['dirsHidden'], f"{u['active']}")
        check('390 外部采集四个分栏都在', u['subtabs'] == ['行业标准', '学术文献', '法律法规', '技术规范'], str(u['subtabs']))
        check('390 外部采集表格改成卡片', u['tableDisp'] == 'block' and u['theadDisp'] == 'none', f"{u['tableDisp']} {u['theadDisp']}")
        check('390 外部采集可查看原文', u['rows'] > 0 and u['hasView'], f"rows={u['rows']} view={u['hasView']}")
        check('390 外部采集无横向溢出', u['docOverflow'] <= 0, f"{u['docOverflow']}")
        shot(pg, 'docs-ext-390.png')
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
        open_ext(pg)
        u = ext_metrics(pg)
        check('320 外部采集无横向溢出', u['docOverflow'] <= 0, str(u['docOverflow']))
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
