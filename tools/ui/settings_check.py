#!/usr/bin/env python3
"""P4-T6 系统设置断言：分节全保留、桌面双栏、手机横向分节条、默认值不动。

用法:
    ./venv/bin/python tools/ui/settings_check.py
前置: 知识中枢在 127.0.0.1:8765 上跑着。

只查呈现：17 个分节、原有控件 ID 与动作、当前设置值全部保留；
桌面（>900）页内分节导航 + 内容双栏，手机（≤900）横向分节条可横滑、44px、吸顶。
不改接口、默认值、保存逻辑与业务口径。
"""
from __future__ import annotations

import json
import os
import urllib.request

from playwright.sync_api import sync_playwright

BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765')
FAILS: list[str] = []

SECTION_NAMES = ['概览', '资料目录', '文件上传', '网络采集', '对话记录', 'WPS同步',
                 '生成设置', '知识图谱', '分类设置', '自动任务', '模型', '对话助手', '机器人渠道',
                 '流程与角色', '插件与 Skill', '权限与出站', '关于与版权']
SECTION_KEYS = ['general', 'dirsync', 'files', 'collect', 'convsync', 'wps',
                'gen', 'graph', 'classify', 'task', 'agent_model', 'agent_chat', 'agent_channels',
                'agent_flow', 'agent_ext', 'agent_policy', 'about']
GROUP_NAMES = ['总览', '内容来源', '知识生产', '运行与接入', '智能写作', '关于']

# 原有设置项 ID：一个都不能少（保存/重载、概览、目录、模型、生成、任务、图谱、上传、手机、对话、技能、关于）
ORIGINAL_IDS = [
    'setLastSaved', 'setLastSavedFooter', 'setGeneratedAt', 'kbStats', 'svcHealth', 'taskStatus',
    'setMobileNav', 'setToc',
    'dsList', 'dsSummary',
    'cfgTemp', 'tempVal', 'cfgTokens', 'cfgPoints', 'cfgDocBatch', 'cfgKpageBatch',
    'swNight', 'cfgNightStart', 'cfgNightEnd', 'swKpage', 'schedBadge',
    'swConvSync', 'cfgSyncMin', 'swExtractD', 'swExtractI',
    'swAutoLink', 'cfgThreshold', 'thVal', 'cfgMaxNodes', 'cfgRefresh',
    'dropzone', 'fileInput', 'dirInput', 'swAutoIngest', 'swKeepOriginal', 'inboxPath', 'docPath',
    'convSyncBox', 'csWbRow',
    'aboutOwner', 'aboutCopyright', 'aboutContact', 'aboutVer',
    'extTabs', 'extBox',
]
# 原有关键动作仍在（onclick 以函数名出现；只查存在，不点保存/删除/采集）
REQUIRED_ACTIONS = ['saveAllSettings', 'loadSettings', 'runTask', 'dsAdd', 'dsScanAll',
                    'setUploadFiles', 'setUploadFolder', 'showOpenHint', 'csLoad',
                    'extRun', 'openExtlib']

# S-606：沿用根 audit.py 的三层降载（AGENTS §9）。系统设置页也有持续计时/轮询，
# 默认关 GPU 合成、冻结 CSS 动画并把 rAF 降到约 2 帧/秒；需要真渲染才设
# KB_AUDIT_GPU=1。只检查布局，不需要动画全速跑。
AUDIT_QUIET_JS = r"""
(() => {
  const CSS = `
    *, *::before, *::after {
      animation-duration: 0s !important;
      animation-delay: 0s !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0s !important;
      transition-delay: 0s !important;
      scroll-behavior: auto !important;
    }
  `;
  function freezeCss() {
    const st = document.createElement('style');
    st.textContent = CSS;
    (document.head || document.documentElement).appendChild(st);
  }
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', freezeCss, {once: true});
  } else {
    freezeCss();
  }
  const SLOW_MS = 500;
  window.requestAnimationFrame = (cb) => window.setTimeout(() => cb(performance.now()), SLOW_MS);
  window.cancelAnimationFrame = (id) => window.clearTimeout(id);
})();
"""


def check(name: str, ok: bool, detail: str = '') -> None:
    print(('  ok   ' if ok else '  FAIL ') + name + ('' if ok else f'  {detail}'))
    if not ok:
        FAILS.append(name)


def _chromium() -> str:
    import glob
    # S-606：Mac 上没装系统 Chromium / Google Chrome 时，沿用界面审计
    # 已在本机使用成功的 Playwright headless shell；此前只认前两个路径，
    # 导致 settings_check 一启动就报“executable doesn't exist”。
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        '/Applications/Chromium.app/Contents/MacOS/Chromium',
    ]
    cands += sorted(
        glob.glob(os.path.expanduser(
            '~/Library/Caches/ms-playwright/chromium_headless_shell-*/*/chrome-headless-shell')),
        reverse=True)
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def fetch_config() -> dict:
    with urllib.request.urlopen(BASE + '/api/config', timeout=30) as r:
        return json.load(r)


def wait_settings(pg) -> None:
    pg.goto(BASE + '/?page=settings', wait_until='domcontentloaded', timeout=90000)
    pg.wait_for_function(
        """() => {
          const v = document.querySelector('#v-settings');
          return v && v.classList.contains('active') &&
            document.querySelector('#setLastSaved') &&
            document.querySelector('#setLastSaved').textContent.trim() !== '-' &&
            document.querySelectorAll('#setToc .set-toc-item').length > 0 &&
            document.querySelectorAll('#setMobileNav .set-mnav-item').length > 0 &&
            document.querySelector('#kbStats .kb-stat');
        }""",
        timeout=60000,
    )
    pg.wait_for_timeout(300)


SNAP = """() => {
  const q = s => document.querySelector(s);
  const qa = s => [...document.querySelectorAll(s)];
  const cs = e => e ? getComputedStyle(e) : null;
  const box = e => {
    if (!e) return null;
    const r = e.getBoundingClientRect();
    return {l: Math.round(r.left), t: Math.round(r.top), w: Math.round(r.width),
            h: Math.round(r.height), r: Math.round(r.right), b: Math.round(r.bottom)};
  };
  const visible = e => !!(e && (e.checkVisibility ? e.checkVisibility() : e.getClientRects().length));
  const toc = q('#setToc'), mnav = q('#setMobileNav'), shell = q('#v-settings .set-shell');
  const main = q('#v-settings .set-main');
  const on = q('#v-settings .set-panel.on');
  const activeToc = q('#setToc .set-toc-item.active');
  const activeMnav = q('#setMobileNav .set-mnav-item.active');
  const cards = qa('#v-settings .set-panel.on .card');
  const heads = qa('#v-settings .set-panel.on .card-hd h3');
  const mobileFit = activeMnav ? (() => {
    const r = activeMnav.getBoundingClientRect(), br = mnav.getBoundingClientRect();
    return {left: Math.round(r.left), right: Math.round(r.right),
            boxL: Math.round(br.left), boxR: Math.round(br.right),
            fully: r.left >= br.left - 1 && r.right <= br.right + 1};
  })() : null;
  const num = id => { const e = q('#' + id); return e ? parseFloat(e.value) : null; };
  const txt = id => (q('#' + id) || {}).value || '';
  const onOff = id => { const e = q('#' + id); return !!(e && e.classList.contains('on')); };
  const cfg = {
    temperature: num('cfgTemp'), max_tokens: num('cfgTokens'),
    points_per_page: num('cfgPoints'), doc_batch: num('cfgDocBatch'),
    kpage_batch: num('cfgKpageBatch'), night_start: txt('cfgNightStart'), night_end: txt('cfgNightEnd'),
    link_threshold: num('cfgThreshold'), max_nodes_display: num('cfgMaxNodes'),
    refresh_interval: num('cfgRefresh'), sync_interval_min: num('cfgSyncMin'),
    inbox_dir: (q('#inboxPath') || {}).textContent || '',
    doc_dir: (q('#docPath') || {}).textContent || '',
    enable_night: onOff('swNight'), enable_kpage: onOff('swKpage'),
    auto_sync: onOff('swConvSync'), extract_decisions: onOff('swExtractD'),
    extract_ideas: onOff('swExtractI'), auto_link: onOff('swAutoLink'),
    auto_ingest: onOff('swAutoIngest'), keep_original: onOff('swKeepOriginal'),
  };
  const wide = qa('#v-settings *').filter(e => {
    if (e.closest('#setMobileNav')) return false;
    const r = e.getBoundingClientRect();
    return r.width > 0 && (r.right > innerWidth + 1 || r.left < -1);
  }).slice(0, 12).map(e => (e.id || e.className || e.tagName).toString().slice(0, 70));
  return {
    view: (q('.view.active') || {}).id || '',
    title: (q('#pageTitle') || {}).textContent || '',
    graph: document.body.classList.contains('graph-page'),
    secCount: qa('#v-settings .set-panel').length,
    secs: (window.SET_SECS || []).map(x => x[0]),
    secNames: (window.SET_SECS || []).map(x => x[1]),
    tocItems: qa('#setToc .set-toc-item').map(e => ({sec: e.dataset.sec, text: e.textContent.trim(), tag: e.tagName})),
    tocGroups: qa('#setToc .set-toc-grp').map(e => e.textContent.trim()),
    tocFoot: (q('#setToc .set-toc-foot') || {}).textContent || '',
    mnavItems: qa('#setMobileNav .set-mnav-item').map(e => ({sec: e.dataset.sec, text: e.textContent.trim(), tag: e.tagName})),
    mnavCount: qa('#setMobileNav .set-mnav-item').length,
    activeToc: activeToc ? activeToc.dataset.sec : '',
    activeTocAria: activeToc ? activeToc.getAttribute('aria-current') : '',
    activeMnav: activeMnav ? activeMnav.dataset.sec : '',
    activeMnavAria: activeMnav ? activeMnav.getAttribute('aria-current') : '',
    activeMnavTag: activeMnav ? activeMnav.tagName : '',
    current: on ? on.dataset.sec : '',
    onCount: qa('#v-settings .set-panel.on').length,
    currentH2: on ? ((on.querySelector('.sp-head h2') || {}).textContent || '').trim() : '',
    pageSub: (q('#pageSub') || {}).textContent || '',
    noToolbar: !!(q('#v-settings') && q('#v-settings').classList.contains('no-toolbar')),
    shellDisplay: cs(shell) && cs(shell).display,
    shellCols: cs(shell) ? cs(shell).gridTemplateColumns : '',
    toc: box(toc), main: box(main), tocDisplay: cs(toc) && cs(toc).display,
    tocPos: cs(toc) && cs(toc).position,
    tocOverflowY: cs(toc) && cs(toc).overflowY,
    mnavDisplay: cs(mnav) && cs(mnav).display,
    mnavPos: cs(mnav) && cs(mnav).position,
    mnavOverflowX: cs(mnav) && cs(mnav).overflowX,
    mnavBox: box(mnav),
    mobileFit,
    mnavScrollW: mnav ? mnav.scrollWidth : 0,
    mnavClientW: mnav ? mnav.clientWidth : 0,
    mnavScrollL: mnav ? Math.round(mnav.scrollLeft) : 0,
    cardBg: cards.length ? cs(cards[0]).backgroundColor : '',
    cardColor: cards.length ? cs(cards[0]).color : '',
    cardH: cards.length ? box(cards[0]).h : 0,
    headH: heads.map(e => Math.round(e.getBoundingClientRect().height)),
    headSW: heads.map(e => e.scrollWidth),
    headCW: heads.map(e => e.clientWidth),
    headTexts: heads.map(e => e.textContent.replace(/\\s+/g, ' ').trim().slice(0, 40)),
    toolbars: qa('#v-settings .settings-toolbar').length,
    toolbarText: (q('#v-settings .settings-toolbar') || {}).textContent.replace(/\\s+/g, ' ').trim(),
    legend: qa('#v-settings .settings-toolbar .fx-legend .fx-badge').map(e => e.textContent.trim()),
    saved: (q('#setLastSaved') || {}).textContent || '',
    ids: Array.from(new Set(%s)).map(id => [id, !!q('#' + id)]),
    actions: Array.from(new Set(%s)).map(fn => [fn, qa('#v-settings [onclick], #v-settings [onchange]').some(e => ((e.getAttribute('onclick') || '') + ' ' + (e.getAttribute('onchange') || '')).includes(fn))]),
    cfg,
    docSW: document.documentElement.scrollWidth, iw: innerWidth,
    contentBox: box(q('#contentArea')),
    contentSW: q('#contentArea').scrollWidth, contentCW: q('#contentArea').clientWidth,
    contentScrollTop: Math.round(q('#contentArea').scrollTop),
    wide,
    visiblePanels: qa('#v-settings .set-panel').filter(visible).map(e => e.dataset.sec),
  };
}""" % (json.dumps(ORIGINAL_IDS), json.dumps(REQUIRED_ACTIONS))


def expected_cfg(api: dict) -> dict:
    ai = api.get('ai') or {}
    sched = api.get('schedule') or {}
    graph = api.get('graph') or {}
    conv = api.get('conversation') or {}
    upload = api.get('upload') or {}
    # 与 templates/main.html 的 applyConfig() 同一套回退值
    return {
        'temperature': float(ai.get('temperature', 0.2)),
        'max_tokens': float(ai.get('max_tokens') or 4000),
        'points_per_page': float(ai.get('points_per_page') or 6),
        'doc_batch': float(sched.get('doc_batch', 50)),
        'kpage_batch': float(sched.get('kpage_batch') or 100),
        'night_start': str(sched.get('night_start') or '18:00'),
        'night_end': str(sched.get('night_end') or '08:30'),
        'link_threshold': float(graph.get('link_threshold', 0.72)),
        'max_nodes_display': float(graph.get('max_nodes_display', 0)),
        'refresh_interval': float(graph.get('refresh_interval') or 8000),
        'sync_interval_min': float(conv.get('sync_interval_min') or 30),
        'inbox_dir': str(upload.get('inbox_dir') or '-'),
        'doc_dir': str(upload.get('doc_dir') or '-'),
        'enable_night': sched.get('enable_night') is not False,
        'enable_kpage': sched.get('enable_kpage') is not False,
        'auto_sync': conv.get('auto_sync') is not False,
        'extract_decisions': conv.get('extract_decisions') is not False,
        'extract_ideas': conv.get('extract_ideas') is not False,
        'auto_link': graph.get('auto_link') is not False,
        'auto_ingest': upload.get('auto_ingest') is not False,
        'keep_original': upload.get('keep_original') is not False,
    }


def cfg_matches(got: dict, exp: dict) -> tuple[bool, list[str]]:
    bad: list[str] = []
    for k, v in exp.items():
        g = got.get(k)
        if isinstance(v, str):
            ok = str(g) == v
        elif isinstance(v, bool):
            ok = bool(g) is v
        else:
            ok = g is not None and abs(float(g) - v) < 1e-9
        if not ok:
            bad.append(f'{k}: {g!r} != {v!r}')
    return (not bad), bad


def main() -> int:
    api = fetch_config()
    exp = expected_cfg(api)
    print('API 当前设置值：', json.dumps(exp, ensure_ascii=False))

    with sync_playwright() as p:
        gpu = os.environ.get('KB_AUDIT_GPU') == '1'
        launch_args = ['--no-sandbox', '--disable-dev-shm-usage']
        if not gpu:
            launch_args += ['--disable-gpu', '--disable-gpu-compositing',
                            '--disable-accelerated-2d-canvas',
                            '--disable-features=CanvasOopRasterization']
        browser = p.chromium.launch(headless=True, executable_path=_chromium(), args=launch_args)
        for w, h in [(1440, 900), (1024, 768), (768, 1024), (390, 844), (320, 568)]:
            print(f'--- {w}x{h} ---')
            ctx = (browser.new_context(viewport={'width': w, 'height': h}, reduced_motion='reduce')
                   if not gpu else browser.new_context(viewport={'width': w, 'height': h}))
            pg = ctx.new_page()
            if not gpu:
                pg.add_init_script(AUDIT_QUIET_JS)
            errs: list[str] = []
            pg.on('console', lambda m: errs.append(m.text[:180]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errs.append('PAGEERROR ' + str(e)[:180]))
            wait_settings(pg)
            pg.evaluate("() => setSec('general', 1)")
            pg.wait_for_timeout(200)
            m = pg.evaluate(SNAP)
            desktop = w > 900

            check(f'{w} 系统设置为当前页', m['view'] == 'v-settings' and m['title'] == '系统设置',
                  f"{m['view']} {m['title']}")
            check(f'{w} 非图谱页，浅色纸面', not m['graph'] and m['cardBg'] == 'rgb(255, 253, 250)'
                  and m['cardColor'] == 'rgb(30, 46, 61)',
                  f"{m['graph']} {m['cardBg']} {m['cardColor']}")
            check(f'{w} 17 个分节全部保留且顺序不变',
                  m['secCount'] == 17 and m['secs'] == SECTION_KEYS
                  and m['secNames'] == SECTION_NAMES,
                  f"{m['secCount']} {m['secs']} {m['secNames']}")
            check(f'{w} 页内导航与手机单独导航全部 17 节',
                  [x['sec'] for x in m['tocItems']] == SECTION_KEYS
                  and [x['text'] for x in m['tocItems']] == SECTION_NAMES
                  and [x['sec'] for x in m['mnavItems']] == SECTION_KEYS
                  and [x['text'] for x in m['mnavItems']] == SECTION_NAMES,
                  f"toc={len(m['tocItems'])} mnav={m['mnavCount']}")
            check(f'{w} 导航分组 6 组齐全',
                  m['tocGroups'] == GROUP_NAMES and '17 个分节' in m['tocFoot'],
                  f"{m['tocGroups']} / {m['tocFoot']}")
            check(f'{w} 导航按钮可焦点化',
                  all(x['tag'] == 'BUTTON' for x in m['tocItems'])
                  and all(x['tag'] == 'BUTTON' for x in m['mnavItems']),
                  f"{[x['tag'] for x in m['tocItems'][:2]]} / {[x['tag'] for x in m['mnavItems'][:2]]}")
            check(f'{w} 默认落在概览且只显示一节',
                  m['current'] == 'general' and m['onCount'] == 1 and m['visiblePanels'] == ['general']
                  and m['activeToc'] == 'general' and m['activeMnav'] == 'general',
                  f"{m['current']} {m['onCount']} {m['visiblePanels']} {m['activeToc']} {m['activeMnav']}")
            check(f'{w} 当前节标题与面包屑一致',
                  m['currentH2'] == '概览' and m['pageSub'] == '概览',
                  f"{m['currentH2']} / {m['pageSub']}")
            check(f'{w} 工具条保留保存全部/重载/效果图例',
                  m['toolbars'] == 1 and '保存全部' in m['toolbarText'] and '重新载入' in m['toolbarText']
                  and '单项改完自动存' in m['toolbarText']
                  and m['legend'] == ['已生效', '需重启', '仅显示', '未生效']
                  and m['saved'] not in ('', '-'),
                  f"{m['toolbars']} {m['toolbarText'][:120]} / {m['legend']} / {m['saved']}")
            missing_ids = [id for id, ok in m['ids'] if not ok]
            missing_actions = [fn for fn, ok in m['actions'] if not ok]
            check(f'{w} 原有控件 ID 全部保留', not missing_ids, str(missing_ids))
            check(f'{w} 原有动作入口全部保留', not missing_actions, str(missing_actions))
            ok_cfg, bad_cfg = cfg_matches(m['cfg'], exp)
            check(f'{w} 当前设置值与接口一致（默认值不被改动）', ok_cfg, str(bad_cfg))
            check(f'{w} 卡片标题不折成竖排、不横向裁切',
                  all(0 < h <= 30 for h in m['headH'])
                  and all(sw <= cw + 1 for sw, cw in zip(m['headSW'], m['headCW'])),
                  f"{list(zip(m['headTexts'], m['headH'], m['headSW'], m['headCW']))[:4]}")

            if desktop:
                check(f'{w} 桌面双栏：页内分节在左，设置在右',
                      m['tocDisplay'] != 'none' and m['shellDisplay'] == 'grid'
                      and len(m['shellCols'].split()) >= 2
                      and m['toc']['w'] >= 150
                      and m['toc']['r'] <= m['main']['l'] - 8
                      and m['mnavDisplay'] == 'none',
                      f"{m['tocDisplay']} {m['shellDisplay']} [{m['shellCols']}] {m['toc']} {m['main']} {m['mnavDisplay']}")
                check(f'{w} 分节导航吸顶', m['tocPos'] == 'sticky', m['tocPos'])
            else:
                check(f'{w} 手机横向分节条（不显示桌面左栏）',
                      m['tocDisplay'] == 'none' and m['mnavDisplay'] == 'flex'
                      and m['mnavPos'] == 'sticky' and m['mnavOverflowX'] == 'auto',
                      f"{m['tocDisplay']} {m['mnavDisplay']} {m['mnavPos']} {m['mnavOverflowX']}")
                check(f'{w} 分节条可横滑且 17 节都在',
                      m['mnavCount'] == 17 and m['mnavScrollW'] > m['mnavClientW']
                      and m['mnavBox']['h'] >= 44,
                      f"{m['mnavCount']} {m['mnavScrollW']}/{m['mnavClientW']} h={m['mnavBox']['h']}")
                item_h = pg.evaluate("() => [...document.querySelectorAll('#setMobileNav .set-mnav-item')].map(e => Math.round(e.getBoundingClientRect().height))")
                check(f'{w} 手机分节条触控高度 ≥44px', all(x >= 44 for x in item_h), str(item_h))
                check(f'{w} 当前分节在分节条中可见', m['mobileFit'] and m['mobileFit']['fully'],
                      str(m['mobileFit']))
                # 分节条在滚动后仍吸在内容区顶部
                if w == 390:
                    pg.evaluate("() => { const c=document.querySelector('#contentArea'); c.scrollTop=320; }")
                    pg.wait_for_timeout(250)
                    st = pg.evaluate("""() => {
                      const c=document.querySelector('#contentArea'), n=document.querySelector('#setMobileNav');
                      const cr=c.getBoundingClientRect(), nr=n.getBoundingClientRect();
                      return {scroll:Math.round(c.scrollTop), top:Math.round(nr.top), ctop:Math.round(cr.top),
                              visible: nr.bottom>cr.top && nr.top<cr.bottom, pos:getComputedStyle(n).position};
                    }""")
                    check(f'{w} 分节条滚动后仍吸顶可见',
                          st['scroll'] > 0 and st['visible'] and st['pos'] == 'sticky'
                          and abs(st['top'] - st['ctop']) <= 2,
                          str(st))
                    pg.evaluate("() => { document.querySelector('#contentArea').scrollTop=0; }")
                    pg.wait_for_timeout(120)

            # 逐节切换：每节标题/高亮/面包屑同步，且不横向溢出
            all_ok = True
            overflow_bad = []
            for key, name in zip(SECTION_KEYS, SECTION_NAMES):
                pg.evaluate("(k) => setSec(k, 1)", key)
                pg.wait_for_timeout(180)
                s = pg.evaluate("""() => {
                  const q=s=>document.querySelector(s), qa=s=>[...document.querySelectorAll(s)];
                  const on=q('#v-settings .set-panel.on');
                  const activeToc=q('#setToc .set-toc-item.active');
                  const activeM=q('#setMobileNav .set-mnav-item.active');
                  const wide=qa('#v-settings *').filter(e=>{
                    if(e.closest('#setMobileNav'))return false;
                    const r=e.getBoundingClientRect();
                    return r.width>0 && (r.right>innerWidth+1 || r.left<-1);
                  }).slice(0,6).map(e=>(e.id||e.className||e.tagName).toString().slice(0,60));
                  const r=()=>{const b=document.querySelector('#setMobileNav').getBoundingClientRect();
                    const a=document.querySelector('#setMobileNav .set-mnav-item.active');
                    if(!a)return null; const ar=a.getBoundingClientRect();
                    return {fully: ar.left>=b.left-1 && ar.right<=b.right+1};
                  };
                  return {current:on&&on.dataset.sec, h2:on?((on.querySelector('.sp-head h2')||{}).textContent||'').trim():'',
                          toc:activeToc&&activeToc.dataset.sec, mnav:activeM&&activeM.dataset.sec,
                          sub:(q('#pageSub')||{}).textContent||'', onCount:qa('#v-settings .set-panel.on').length,
                          docSW:document.documentElement.scrollWidth, iw:innerWidth,
                          contentSW:q('#contentArea').scrollWidth, contentCW:q('#contentArea').clientWidth,
                          wide, fit:r(), scroll:Math.round(q('#contentArea').scrollTop)};
                }""")
                if not (s['current'] == key and s['h2'] == name and s['toc'] == key
                        and s['mnav'] == key and s['sub'] == name and s['onCount'] == 1):
                    all_ok = False
                    print(f'  FAIL {w} 切换 {key}: {s}')
                if s['docSW'] > s['iw'] or s['contentSW'] > s['contentCW'] + 1 or s['wide'] or s['scroll'] > 2:
                    overflow_bad.append((key, s['docSW'], s['iw'], s['contentSW'], s['contentCW'],
                                         s['wide'], s['scroll']))
                if not desktop and not (s['fit'] and s['fit']['fully']):
                    overflow_bad.append((key + '-nav', s['fit']))
            check(f'{w} 17 节逐一切换，标题/高亮/面包屑同步', all_ok)
            check(f'{w} 每节切换后无横向溢出且回到顶部', not overflow_bad, str(overflow_bad[:3]))

            # 点击真实入口：桌面点左栏分节；手机点横向分节条
            if desktop:
                pg.locator('#setToc .set-toc-item[data-sec="agent_model"]').first.click()
            else:
                pg.locator('#setMobileNav .set-mnav-item[data-sec="agent_model"]').first.click()
            pg.wait_for_timeout(300)
            clicked = pg.evaluate("""() => {
              const on=document.querySelector('#v-settings .set-panel.on');
              const t=document.querySelector('#setToc .set-toc-item.active');
              const m=document.querySelector('#setMobileNav .set-mnav-item.active');
              return {current:on&&on.dataset.sec, toc:t&&t.dataset.sec, mnav:m&&m.dataset.sec,
                      h2:on?((on.querySelector('.sp-head h2')||{}).textContent||'').trim():''};
            }""")
            check(f'{w} 点击分节导航可切换并同步高亮',
                  clicked['current'] == 'agent_model' and clicked['toc'] == 'agent_model'
                  and clicked['mnav'] == 'agent_model' and clicked['h2'] == '模型',
                  str(clicked))
            if desktop:
                check(f'{w} 当前分节 aria-current 同步',
                      pg.get_attribute('#setToc .set-toc-item.active', 'aria-current') == 'true',
                      str(pg.get_attribute('#setToc .set-toc-item.active', 'aria-current')))
            else:
                # 当前节滚到中间后，不能再被横条裁掉
                fit2 = pg.evaluate("""() => {
                  const b=document.querySelector('#setMobileNav').getBoundingClientRect();
                  const a=document.querySelector('#setMobileNav .set-mnav-item.active').getBoundingClientRect();
                  return {left:Math.round(a.left), right:Math.round(a.right),
                          boxL:Math.round(b.left), boxR:Math.round(b.right)};
                }""")
                check(f'{w} 切换后当前分节在横条中完整可见',
                      fit2['left'] >= fit2['boxL'] - 1 and fit2['right'] <= fit2['boxR'] + 1, str(fit2))

            check(f'{w} 控制台无报错', not errs, str(errs[:3]))
            ctx.close()

        browser.close()

    print('== SETTINGS: %s ==' % ('OK' if not FAILS else f'FAIL {len(FAILS)}'))
    return 0 if not FAILS else 1


if __name__ == '__main__':
    raise SystemExit(main())
