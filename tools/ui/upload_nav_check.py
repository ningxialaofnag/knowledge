#!/usr/bin/env python3
"""S-737 断言：上传文章进母菜单 + 语义检索并入知识图谱页。

覆盖：
  1. 左侧母菜单「语义检索」位置改为「上传文章」，语义检索不再占菜单；
  2. 上传文章页复用原上传整块（目标目录、选文件、上传整个文件夹、拖拽区），
     真实选一个 txt 文件上传成功，并可在 /api/fs/list 查到；测后删除测试文件；
  3. 知识图谱页有「知识图谱 / 语义检索」二级切换，检索与问答可用；
  4. 知识概览「语义检索」快捷按钮、旧 `?page=search` 链接都落到图谱页检索二级页；
  5. 手机 390 宽度无横向溢出、无控制台报错。

用法:
    KB_WEB_BASE=http://127.0.0.1:18765 ./venv/bin/python tools/ui/upload_nav_check.py
前置: 隔离 dev 实例在跑（不要打生产库）。
"""
from __future__ import annotations

import os
import sys
import tempfile
import uuid

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:18765').rstrip('/')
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


def new_page(ctx):
    pg = ctx.new_page()
    pg.on('console', lambda m: PAGE_ERRORS.append(m.text[:180]) if m.type == 'error' else None)
    pg.on('pageerror', lambda e: PAGE_ERRORS.append('PAGEERROR ' + str(e)[:180]))
    return pg


def info(pg, js: str, *args):
    return pg.evaluate(js, *args)


def shot(pg, name: str) -> None:
    out = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(
        os.path.abspath(__file__)))), 'docs', 'shots', 'ui-audit')
    try:
        os.makedirs(out, exist_ok=True)
        pg.screenshot(path=os.path.join(out, name))
    except Exception:
        pass


def nav_metrics(pg) -> dict:
    return info(pg, """() => {
      const vis = [...document.querySelectorAll('.side .nav-item')]
        .filter(e => getComputedStyle(e).display !== 'none' && e.getClientRects().length);
      return {
        labels: vis.map(e => (e.querySelector('.nav-label') || {}).textContent?.trim() || ''),
        pages: vis.map(e => e.dataset.page || ''),
        active: (document.querySelector('.side .nav-item.active') || {}).dataset?.page || '',
        overflow: document.documentElement.scrollWidth - innerWidth,
      };
    }""")


def upload_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const cs = e => e ? getComputedStyle(e) : null;
      const btn = t => [...document.querySelectorAll('#v-upload .up-actions .btn')]
        .find(b => b.textContent.includes(t));
      const b1 = btn('选择文件'), b2 = btn('上传整个文件夹');
      const hero = q('#v-upload .up-hero');
      const wrap = q('#uploadWrap'), drop = q('#fsDrop');
      let dropOnDrag = '';
      if (wrap && drop) {
        wrap.classList.add('dragging');
        dropOnDrag = cs(drop)?.display || '';
        wrap.classList.remove('dragging');
      }
      return {
        active: (q('.view.active') || {}).id || '',
        title: (q('#pageTitle') || {}).textContent || '',
        target: (q('#upTargetPath') || {}).textContent?.trim() || '',
        hasFile: !!q('#fsFileInput'),
        hasDir: !!q('#fsDirInput'),
        pickFile: !!(b1 && b1.getClientRects().length),
        pickFolder: !!(b2 && b2.getClientRects().length),
        hasDrop: !!q('#uploadWrap .fs-drop'),
        heroH: hero ? Math.round(hero.getBoundingClientRect().height) : 0,
        changeBtn: !!q('#fsDest button'),
        overflow: document.documentElement.scrollWidth - innerWidth,
        vOverflow: document.documentElement.scrollHeight - innerHeight,
        dropDisp: cs(drop)?.display || '',
        dropOnDrag,
      };
    }""")


def nebula_metrics(pg) -> dict:
    return info(pg, """() => {
      const q = s => document.querySelector(s);
      const vis = e => {
        if (!e || !e.getClientRects().length) return false;
        const s = getComputedStyle(e);
        return s.display !== 'none' && s.visibility !== 'hidden';
      };
      const frame = q('#nebulaFrame');
      const fr = frame ? frame.getBoundingClientRect() : null;
      const sp = q('#nebulaPaneSearch');
      return {
        active: (q('.view.active') || {}).id || '',
        title: (q('#pageTitle') || {}).textContent || '',
        activeNav: (q('.side .nav-item.active') || {}).dataset?.page || '',
        tabs: [...document.querySelectorAll('#v-nebula .nebula-subtab')]
          .map(b => b.textContent.trim()),
        activeSub: (q('#v-nebula .nebula-subtab.active') || {}).dataset?.nebulaTab || '',
        graphPane: vis(q('#nebulaPaneGraph')),
        searchPane: vis(sp),
        frameVisible: vis(frame),
        frameH: fr ? Math.round(fr.height) : 0,
        frameW: fr ? Math.round(fr.width) : 0,
        src: frame ? (frame.getAttribute('src') || '') : '',
        searchInput: vis(q('#searchInput')),
        searchBtn: vis(q('#searchBtn')),
        askBtn: vis(q('#askBtn')),
        activeId: document.activeElement ? (document.activeElement.id || '') : '',
        results: document.querySelectorAll('#searchResults .result-card').length,
        resultsText: (q('#searchResults') || {}).innerText?.trim().slice(0, 120) || '',
        statusText: (q('#searchStatus') || {}).innerText?.trim().slice(0, 120) || '',
        overflow: document.documentElement.scrollWidth - innerWidth,
      };
    }""")


def main() -> int:
    tmp = tempfile.NamedTemporaryFile('w', suffix='.txt', delete=False, encoding='utf-8')
    name = f's737-upload-{uuid.uuid4().hex[:8]}.txt'
    tmp_path = os.path.join(tempfile.gettempdir(), name)
    tmp.close()
    os.unlink(tmp.name)
    with open(tmp_path, 'w', encoding='utf-8') as f:
        f.write('S-737 上传文章页功能验证。\n知识中枢上传接口与页面联动测试。\n')
    uploaded_path = ''

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=_chromium(),
                                        args=['--no-sandbox', '--disable-dev-shm-usage'])

            # ---------- 1440 桌面 ----------
            ctx = browser.new_context(viewport={'width': 1440, 'height': 900})
            pg = new_page(ctx)
            pg.goto(BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(2200)

            nav = nav_metrics(pg)
            check('1440 母菜单八项且上传文章替换语义检索',
                  nav['labels'] == ['智能写作', '知识概览', '上传文章', '知识页', '文档管理', '知识图谱', '评估优化', '系统设置']
                  and '语义检索' not in nav['labels'],
                  str(nav['labels']))
            check('1440 上传文章在语义检索原来的位置（第 3 项）',
                  nav['pages'][2] == 'upload' and nav['pages'][1] == 'dash' and nav['pages'][3] == 'wiki',
                  str(nav['pages']))

            # 从这里点菜单进入上传文章
            pg.locator('.side .nav-item[data-page="upload"]').click()
            pg.wait_for_timeout(900)
            u = upload_metrics(pg)
            check('1440 上传文章是独立页面', u['active'] == 'v-upload' and u['title'] == '上传文章',
                  f"{u['active']} / {u['title']}")
            check('1440 上传页有目标目录与更改入口',
                  bool(u['target']) and u['changeBtn'], f"{u['target']} / {u['changeBtn']}")
            check('1440 上传页有选文件与上传整个文件夹',
                  u['pickFile'] and u['pickFolder'] and u['hasFile'] and u['hasDir'],
                  f"file={u['pickFile']} folder={u['pickFolder']} inputs={u['hasFile']}/{u['hasDir']}")
            check('1440 上传页有拖拽区且拖入时显示',
                  u['hasDrop'] and u['dropDisp'] == 'none' and u['dropOnDrag'] == 'flex',
                  f"default={u['dropDisp']} drag={u['dropOnDrag']}")
            check('1440 上传页无横向溢出', u['overflow'] <= 0, str(u['overflow']))
            shot(pg, 's737-upload-1440.png')

            # 目标目录弹窗
            pg.locator('#fsDest button', has_text='更改上传文件夹').click()
            pg.wait_for_timeout(600)
            check('1440 更改上传目标弹窗可打开',
                  pg.locator('#modalTitle').inner_text() == '选择上传目标文件夹',
                  pg.locator('#modalTitle').inner_text())
            pg.keyboard.press('Escape')
            pg.wait_for_timeout(300)

            # 真实选择文件并上传（走隐藏 input 的选文件按钮）
            with pg.expect_file_chooser(timeout=15000) as fc:
                pg.locator('#v-upload .up-actions .btn', has_text='选择文件').click()
            fc.value.set_files(tmp_path)
            try:
                pg.wait_for_function("() => document.querySelector('#upPanel')?.classList.contains('on')", timeout=20000)
            except Exception:
                pass
            panel_on = info(pg, "() => !!document.querySelector('#upPanel.on')")
            try:
                pg.wait_for_function("() => { const b=document.querySelector('#upGo'); return b && getComputedStyle(b).display !== 'none'; }", timeout=90000)
            except Exception:
                pass
            up_done = info(pg, """() => {
              const q = s => document.querySelector(s);
              const go = q('#upGo');
              return {
                on: !!q('#upPanel.on'),
                goShown: !!go && getComputedStyle(go).display !== 'none',
                eta: (q('#upEta') || {}).textContent || '',
                log: (q('#upLog') || {}).innerText?.trim().slice(0, 200) || '',
                title: (q('#upTitle') || {}).textContent || '',
              };
            }""")
            check('1440 上传进度面板出现并完成', panel_on and up_done['goShown']
                  and ('已上传' in up_done['eta'] or '上传完成' in up_done['title']),
                  str(up_done))

            listed = info(pg, """async (name) => {
              const r = await fetch('/api/fs/list?path=&q=' + encodeURIComponent(name),
                {headers: {'X-KB-Shell': '1', 'Accept': 'application/json'}});
              return await r.json();
            }""", name)
            files = listed.get('files') or listed.get('items') or []
            found = [f for f in files if name in str(f.get('path') or f.get('name') or '')]
            check('1440 上传的文件可在文档库查到', bool(listed.get('ok')) and bool(found),
                  str(listed)[:200])
            if found:
                uploaded_path = str(found[0].get('path') or name)

            # “查看目录”跳到文档管理文章区
            pg.locator('#upGo').click()
            pg.wait_for_timeout(900)
            check('1440 上传完成可跳到文档管理',
                  info(pg, "() => (document.querySelector('.view.active') || {}).id") == 'v-docs')

            # 知识图谱页 + 语义检索二级页
            pg.locator('.side .nav-item[data-page="nebula"]').click()
            try:
                pg.wait_for_function(
                    "() => { const f=document.getElementById('nebulaFrame'); return f && f.getClientRects().length > 0 && f.getBoundingClientRect().height > 200; }",
                    timeout=20000)
            except Exception:
                pass
            pg.wait_for_timeout(800)
            n = nebula_metrics(pg)
            check('1440 知识图谱页仍在母菜单且激活',
                  n['active'] == 'v-nebula' and n['activeNav'] == 'nebula' and n['title'] == '知识图谱',
                  f"{n['active']} nav={n['activeNav']} title={n['title']}")
            check('1440 知识图谱页有知识图谱/语义检索二级切换',
                  n['tabs'] == ['知识图谱', '语义检索'] and n['activeSub'] == 'graph',
                  f"{n['tabs']} active={n['activeSub']}")
            check('1440 默认显示知识图谱 iframe',
                  n['graphPane'] and n['frameVisible'] and n['frameH'] > 200 and not n['searchPane']
                  and '/nebula/universe/' in n['src'],
                  f"graph={n['graphPane']} frame={n['frameVisible']} h={n['frameH']} src={n['src']}")

            pg.locator('#nebulaTabSearch').click()
            pg.wait_for_timeout(600)
            n = nebula_metrics(pg)
            check('1440 切到语义检索二级页',
                  n['searchPane'] and not n['graphPane'] and not n['frameVisible']
                  and n['activeSub'] == 'search' and n['title'] == '语义检索',
                  f"search={n['searchPane']} graph={n['graphPane']} sub={n['activeSub']} title={n['title']}")
            check('1440 语义检索页保留输入框/检索/问答',
                  n['searchInput'] and n['searchBtn'] and n['askBtn'], str(n))
            check('1440 进入语义检索后输入框第一焦点', n['activeId'] == 'searchInput', n['activeId'])
            check('1440 语义检索页无横向溢出', n['overflow'] <= 0, str(n['overflow']))
            shot(pg, 's737-nebula-search-1440.png')

            pg.fill('#searchInput', '全量数据贯通')
            pg.locator('#searchBtn').click()
            try:
                pg.wait_for_function(
                    "() => document.querySelectorAll('#searchResults .result-card').length > 0 || document.querySelector('#searchResults .empty') || document.querySelector('#searchStatus .empty')",
                    timeout=40000)
            except Exception:
                pass
            pg.wait_for_timeout(300)
            n = nebula_metrics(pg)
            check('1440 语义检索能返回结果或空态提示',
                  n['results'] > 0 or bool(n['resultsText']) or bool(n['statusText']),
                  f"cards={n['results']} status={n['statusText']} results={n['resultsText']}")

            pg.locator('#nebulaTabGraph').click()
            pg.wait_for_timeout(500)
            n = nebula_metrics(pg)
            check('1440 可切回知识图谱并恢复 iframe',
                  n['graphPane'] and n['frameVisible'] and n['activeSub'] == 'graph'
                  and n['title'] == '知识图谱',
                  f"graph={n['graphPane']} frame={n['frameVisible']} title={n['title']}")

            # 知识概览快捷按钮
            pg.locator('.side .nav-item[data-page="dash"]').click()
            pg.wait_for_timeout(900)
            pg.locator('#v-dash .hero-actions button', has_text='语义检索').click()
            pg.wait_for_timeout(700)
            n = nebula_metrics(pg)
            check('1440 知识概览语义检索快捷按钮落到图谱页检索二级页',
                  n['active'] == 'v-nebula' and n['activeSub'] == 'search' and n['searchPane']
                  and 'page=nebula' in pg.url and 'tab=search' in pg.url,
                  f"{n['active']} sub={n['activeSub']} url={pg.url}")

            # 旧链接兼容
            pg.goto(BASE + '/?page=search', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(1600)
            n = nebula_metrics(pg)
            check('1440 旧 ?page=search 落到图谱页检索二级页',
                  n['active'] == 'v-nebula' and n['activeSub'] == 'search' and n['searchPane'],
                  f"{n['active']} sub={n['activeSub']} url={pg.url}")
            check('1440 旧链接 URL 归一为 page=nebula&tab=search',
                  'page=nebula' in pg.url and 'tab=search' in pg.url, pg.url)
            check('1440 桌面 控制台无报错', not PAGE_ERRORS, '；'.join(PAGE_ERRORS[:3]))
            ctx.close()

            # ---------- 390 手机 ----------
            PAGE_ERRORS.clear()
            ctx = browser.new_context(viewport={'width': 390, 'height': 844})
            pg = new_page(ctx)
            pg.goto(BASE + '/?page=upload', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(1400)
            u = upload_metrics(pg)
            check('390 上传页激活', u['active'] == 'v-upload' and u['title'] == '上传文章',
                  f"{u['active']} {u['title']}")
            check('390 上传按钮与拖拽区可见', u['pickFile'] and u['pickFolder'] and u['hasDrop'])
            check('390 上传页无横向溢出', u['overflow'] <= 0, str(u['overflow']))
            shot(pg, 's737-upload-390.png')
            pg.goto(BASE + '/?page=nebula&tab=search', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(1200)
            n = nebula_metrics(pg)
            check('390 图谱页检索二级页激活',
                  n['active'] == 'v-nebula' and n['activeSub'] == 'search' and n['searchPane'],
                  f"{n['active']} {n['activeSub']}")
            check('390 语义检索输入框可见', n['searchInput'] and n['searchBtn'] and n['askBtn'])
            check('390 语义检索页无横向溢出', n['overflow'] <= 0, str(n['overflow']))
            pg.goto(BASE + '/?page=nebula', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(1000)
            n = nebula_metrics(pg)
            check('390 图谱页二级切换可见且 iframe 有高度',
                  n['tabs'] == ['知识图谱', '语义检索'] and n['frameVisible'] and n['frameH'] > 150,
                  f"{n['tabs']} frame={n['frameVisible']} h={n['frameH']}")
            check('390 控制台无报错', not PAGE_ERRORS, '；'.join(PAGE_ERRORS[:3]))
            ctx.close()
            browser.close()
    finally:
        # 清理测试上传的文件，避免测试数据留在 dev 文档库。
        if uploaded_path:
            try:
                from urllib.request import Request, urlopen
                import json as _json
                req = Request(BASE + '/api/docs/delete', method='POST',
                              data=_json.dumps({'paths': [uploaded_path], 'delete_files': True}).encode(),
                              headers={'Content-Type': 'application/json', 'X-KB-Shell': '1'})
                urlopen(req, timeout=15).read()
            except Exception:
                pass
        try:
            os.unlink(tmp_path)
        except OSError:
            pass

    print()
    if FAILS:
        print(f'FAILED {len(FAILS)}: {FAILS}')
        print('== UPLOAD-NAV: FAIL ==')
        return 1
    print('== UPLOAD-NAV: OK ==')
    return 0


if __name__ == '__main__':
    sys.exit(main())
