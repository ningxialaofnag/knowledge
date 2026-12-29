#!/usr/bin/env python3
"""多场景一体化巡检（手机 / 平板 / 电脑一次过）

和 matrix.py 的区别：matrix 只查「元素越界」，本工具在越界之外还查「能不能用」——
按钮是否可见可点、抽屉/弹窗有没有返回路径、标签切换会不会丢内容、控制台有没有报错，
并按真实设备档位（含手机横屏、平板竖/横、窄笔记本）逐档跑，避免「手机修好、平板坏了」。

用法:
  venv/bin/python tools/ui/audit.py                    # 全档位全页面
  venv/bin/python tools/ui/audit.py --profiles 375x667,1024x768
  venv/bin/python tools/ui/audit.py --pages agent
  venv/bin/python tools/ui/audit.py --quick            # 只跑关键 6 档

输出:
  docs/shots/ui-audit/<w>x<h>_<page>.png
  docs/shots/ui-audit/audit.json
  末行打印 `== FAIL: N ==`，N 必须为 0
"""
import json
import os
import sys
import argparse
import glob
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(BASE, 'docs/shots/ui-audit')
URL = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765/').rstrip('/') + '/'

# 菜单口径（2026-12-21 合并后）：工作台/知识/管理共八项；旧 extlib/conv/graph/nexus
# 已不在菜单中（/nebula 已统一为知识星图 iframe）。
PAGES = [('dash', '知识概览'), ('agent', '智能写作'), ('upload', '上传文章'), ('docs', '文档管理'),
         ('wiki', 'Wiki知识'), ('nebula', '知识图谱'),
         ('eval', '评估优化'), ('settings', '系统设置')]

# S-595：界面审计只需要静态布局，默认关 GPU 合成、冻结 CSS 动画并把 rAF 降到约 2 帧/秒。
# 三者一起用，避免星云/粒子循环在多核上空转；确需真渲染才设 KB_AUDIT_GPU=1。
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

# 新版云图（/nebula/nexus）：独立页，不进 SPA。查三件事：
# 1) 卡片有没有被顶出屏幕（上/下越界）
# 2) 横向内容比屏幕宽时，滚动容器必须真的能滑（2026-12-11 的坑：
#    overflow 放在 #world 上，#world 宽=内容宽，永远滑不动，手机上 3/4 的列够不到）
# 3) 同高的卡片不许互相压住
# 新版云图三个视图各量一次 + 详细页单独量。2026-12-11 用户提的三件事都在这：
#   ① 首页必须是星云（不是一屏卡片）② 层级星链要能逐级下钻 ③ 详细页要有「关联性」且点得动
GEOM = """() => {
  const ns2 = [...document.querySelectorAll('#nodes .n')].map(n => {
    const r = n.getBoundingClientRect();
    return {text: n.textContent, left: r.left, width: r.width, top: r.top, bottom: r.bottom};
  });
  const ns = ns2.map(o => ({l: o.left, r: o.left + o.width, t: o.top, b: o.bottom}));
  const W = innerWidth, H = innerHeight;
  const over = [];
  for (let i = 0; i < ns.length; i++) for (let j = i + 1; j < ns.length; j++) {
    const A = ns[i], B = ns[j];
    if (Math.abs((A.t + A.b) / 2 - (B.t + B.b) / 2) < 14 && !(A.r <= B.l + 1 || B.r <= A.l + 1)) {
      over.push([ns2[i].text.trim().slice(0, 12), ns2[j].text.trim().slice(0, 12)]);
    }
  }
  const offL = ns2.filter(o => o.left < -1).map(o => [o.text.trim().slice(0, 10), Math.round(o.left)]).slice(0, 3);
  const offR = ns2.filter(o => o.left + o.width > W + 1).map(o => [o.text.trim().slice(0, 10), Math.round(o.left + o.width - W)]).slice(0, 3);
  const st = document.querySelector('#stage');
  const cs = getComputedStyle(st);
  const b = document.querySelector('#banner');
  return {nodes: ns.length, offY: ns.filter(x => x.b > H + 1 || x.t < -1).length,
          over: over.length, overPairs: over.slice(0, 4), offL, offR,
          banner: !!(b && b.classList.contains('show')),
          scrollable: st.scrollWidth - st.clientWidth,
          canScroll: cs.overflowX === 'auto' || cs.overflowX === 'scroll',
          rightMost: Math.round(ns.length ? Math.max(...ns.map(x => x.r)) : 0), W};
}"""

DETAIL = """() => {
  const dr = document.querySelector('#drawer'), db = document.querySelector('#db');
  if (!dr || !db) return {open: false};
  const r = dr.getBoundingClientRect();
  const wide = [...db.querySelectorAll('*')].filter(e => {
    const b = e.getBoundingClientRect();
    return b.width > r.width + 2 || b.right > r.right + 2;
  }).length;
  return {open: dr.classList.contains('show'), left: Math.round(r.left),
          right: Math.round(r.right), w: Math.round(r.width),
          secs: db.querySelectorAll('.sec').length,
          rels: db.querySelectorAll('[data-doc]').length,
          ents: db.querySelectorAll('[data-ent]').length,
          wide, scroll: db.scrollHeight, W: innerWidth,
          barH: (dr.querySelector('.db') || {}).clientHeight || 0,
          text: db.textContent.replace(/\\s+/g, ' ').slice(0, 60)};
}"""

PROFILES = [
    (320, 568, '最窄手机'),
    (360, 640, '安卓小屏'),
    (375, 667, 'iPhone 8'),
    (390, 844, 'iPhone 13/14'),
    (414, 896, 'iPhone Plus'),
    (844, 390, '手机横屏'),
    (600, 960, '小平板竖'),
    (768, 1024, 'iPad 竖'),
    (820, 1180, 'iPad Air 竖'),
    (1024, 768, 'iPad 横'),
    (1110, 834, '窄笔记本/平板横'),
    (1180, 820, '小笔记本'),
    (1270, 825, 'MacBook 窗口（用户实测档）'),
    (1280, 800, '笔记本'),
    (1366, 768, '笔记本宽'),
    (1440, 900, '桌面'),
    (1920, 1080, '全高清'),
]
QUICK = '320x568,375x667,390x844,768x1024,1024x768,1440x900'

# 越界 / 硬裁（同 matrix，另加「被祖先裁剪且不可滚动」）
MAPPROBE = r"""() => {
  const W = window.innerWidth, H = window.innerHeight, off = [];
  const de = document.documentElement;
  const cv = document.getElementById('cv');
  const box = cv ? cv.getBoundingClientRect() : null;
  if (!box || box.width < 60 || box.height < 60) off.push({name:'canvas 缺失/过小', w: box && Math.round(box.width)});
  if (box && (box.right > W + 1 || box.bottom > H + 1)) off.push({name:'canvas 越界', r: Math.round(box.right), b: Math.round(box.bottom)});
  const nav = document.querySelectorAll('.nav .nv').length;
  if (nav < 8) off.push({name:'菜单项缺失', n: nav});
  if (W >= 1100) {
    const rail = document.querySelector('.rail');
    const rb = rail ? rail.getBoundingClientRect() : null;
    if (!rb || rb.width < 60) off.push({name:'左菜单未显示', w: rb && Math.round(rb.width)});
  } else if (W <= 860) {
    const burger = document.querySelector('.burger');
    const bb = burger ? burger.getBoundingClientRect() : null;
    if (!bb || bb.width < 24) off.push({name:'手机菜单按钮缺失'});
  }
  return {off, docOverflow: Math.max(0, de.scrollWidth - W), vOverflow: Math.max(0, de.scrollHeight - H)};
}"""

GRAPHCHECK = r"""() => {
  const W = innerWidth, out = {docOverflow: Math.max(0, document.documentElement.scrollWidth - W), rows: 0, off: []};
  for (const el of document.querySelectorAll('.pane .row, .pane .rel, .pane .crumb, .pane .phead .tq, .pane .more')) {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden') continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    out.rows++;
    if (r.right > W + 1.5 || r.left < -1.5) out.off.push({c: String(el.className).slice(0, 40), l: Math.round(r.left), r: Math.round(r.right)});
  }
  const pb = document.querySelector('.pane[style*="flex"] .pbody') || document.querySelector('#tbody');
  return out;
}"""

# 窄屏知识星图三档焦距的文字标签：总览是五团名，图谱是选中团名，文档页是业务域名。
# 2026-12-16 用户：「图是出来了，文字没了……后面几张图都没文字，都不知道是啥东西」。
MOBILE_TABS = r"""() => new Promise(resolve => {
  const f = document.getElementById('nebulaFrame');
  const w = f ? f.contentWindow : null;
  const d = w ? w.document : null;
  if (!w || !d) return resolve({error: 'no-frame'});
  const snap = () => {
    const u = w.__KHUniverse;
    const mg = u && u.mobileGraph ? u.mobileGraph() : null;
    return mg ? {view: mg.view, selected: mg.selected, labels: mg.labels,
                 labelText: mg.labelText} : null;
  };
  const click = sel => { const b = d.querySelector(sel); if (b) b.click(); };
  const out = {};
  click('#m-tabs [data-mview="focus"]');
  setTimeout(() => {
    out.focus = snap();
    click('#m-tabs [data-mview="library"]');
    setTimeout(() => {
      out.library = snap();
      click('#m-tabs [data-mview="overview"]');
      setTimeout(() => resolve(out), 300);
    }, 450);
  }, 450);
});"""

PROBE = r"""() => {
  const W = window.innerWidth, H = window.innerHeight, out = [];
  const root = document.querySelector('.view.active');
  if(!root) return {off:[], docOverflow:0, vOverflow:0};
  const scrollable = el => {
    let p = el.parentElement;
    while (p) { const ps = getComputedStyle(p);
      if ((ps.overflowX === 'auto' || ps.overflowX === 'scroll') && p.scrollWidth > p.clientWidth + 2) return true;
      if ((ps.overflowY === 'auto' || ps.overflowY === 'scroll') && p.scrollHeight > p.clientHeight + 2 && ps.overflowX !== 'visible') return false;
      p = p.parentElement;
    }
    return false;
  };
  for (const el of root.querySelectorAll('*')) {
    const s = getComputedStyle(el);
    if (s.display === 'none' || s.visibility === 'hidden' || parseFloat(s.opacity) === 0) continue;
    if (el.closest('.gsearch-drop, .toast-wrap')) continue;
    if (el.closest('.gdetail:not(.show), .modal-mask:not(.show), .side:not(.open), .agent-side:not(.open), .agent-right:not(.open)')) continue;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) continue;
    let bad = r.right > W + 1.5 || r.left < -1.5;
    // 横向被裁且没有可滚动祖先、也没有省略号
    if (!bad && el.scrollWidth > el.clientWidth + 2 && s.overflowX === 'hidden'
        && s.textOverflow !== 'ellipsis' && el.children.length === 0) bad = true;
    if (!bad) continue;
    if (scrollable(el)) continue;
    out.push({tag: el.tagName.toLowerCase(), cls: (el.className || '').toString().slice(0, 44),
              right: Math.round(r.right), left: Math.round(r.left), w: Math.round(r.width),
              txt: (el.textContent || '').trim().slice(0, 24)});
  }
  return {off: out.slice(0, 20),
          docOverflow: document.documentElement.scrollWidth - window.innerWidth,
          vOverflow: document.documentElement.scrollHeight - window.innerHeight};
}"""

# 可用性探针：关键控件是否真的看得见、点得到
UX = r"""() => {
  const W = window.innerWidth, H = window.innerHeight;
  const vis = sel => {
    const e = document.querySelector(sel);
    if (!e) return null;
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    const shown = s.display !== 'none' && s.visibility !== 'hidden' && parseFloat(s.opacity) > 0.05;
    return {shown, w: Math.round(r.width), h: Math.round(r.height),
            top: Math.round(r.top), bottom: Math.round(r.bottom),
            left: Math.round(r.left), right: Math.round(r.right),
            inX: r.left >= -1 && r.right <= W + 1,
            inY: r.bottom <= H + 1 && r.top >= -1};
  };
  const row = document.getElementById('agentFilters');
  const chips = row ? Array.from(row.querySelectorAll('.fchip')) : [];
  const tops = chips.map(c => Math.round(c.getBoundingClientRect().top));
  const lines = tops.length ? new Set(tops).size : 0;
  return {
    attach: vis('#agentAttachBtn'),
    send: vis('#agentSend'),
    q: vis('#agentQ'),
    chat: vis('#agentChat'),
    tabs: Array.from(document.querySelectorAll('.agent-tabs .atab')).map(b => vis('.agent-tabs .atab')),
    tabCount: document.querySelectorAll('.agent-tabs .atab').length,
    wf: vis('.wf-btn'),
    chips: chips.length, chipLines: lines,
    filterOverflowX: row ? row.scrollWidth - row.clientWidth : 0,
    drawerBtns: {side: vis('.agent-panel-btn[title="历史对话"]'), right: vis('.agent-panel-btn[title="资料提供区与证据工作区"]')},
    modalFt: null
  };
}"""


# /agent（唯一的对话窗口）：输入条、素材按钮、整页不横向溢出；再打开素材面板量一遍
AGENTPROBE = r"""() => {
  const W = innerWidth, H = innerHeight, off = [];
  const c = document.querySelector('#composer');
  if (!c) off.push({name: '输入框缺失'});
  const b = document.querySelector('#matBtn');
  if (!b) off.push({name: '素材按钮缺失'});
  else {
    const r = b.getBoundingClientRect();
    if (r.right > W + 1 || r.bottom > H + 1) off.push({name: '素材按钮出屏', r: Math.round(r.right)});
    if (r.width < 36) off.push({name: '素材按钮被挤没', w: Math.round(r.width), text: (b.textContent || '').trim()});
  }
  const sd = document.querySelector('#sendBtn');
  const sr = sd && sd.getBoundingClientRect();
  if (!sr || sr.width < 24) off.push({name: '发送按钮缺失'});
  const sp = document.querySelector('#sideSplit'), sdx = document.querySelector('#side');
  if (W > 900){
    if (!sp) off.push({name: '侧栏拖拽条缺失'});
    const sb = sdx ? sdx.getBoundingClientRect() : null;
    if (!sb || sb.width < 120) off.push({name: '侧栏宽度异常', w: sb ? Math.round(sb.width) : 0});
  }
  // 正文列左右两条拖拽边：电脑上必须有、手机档不许出现（否则和横滑抢手势）
  const gl = document.querySelector('#chatGutL'), gr = document.querySelector('#chatGutR');
  const gutDisp = g => g ? getComputedStyle(g).display : 'none';
  const inner = document.querySelector('#composer .inner');
  const chatW = parseFloat(getComputedStyle(document.documentElement).getPropertyValue('--chat-w')) || 0;
  if (!gl || !gr) off.push({name: '正文拖拽边缺失'});
  else if (W > 900 && (gutDisp(gl) === 'none' || gutDisp(gr) === 'none')) off.push({name: '桌面不显示正文拖拽边'});
  else if (W <= 900 && gutDisp(gl) !== 'none') off.push({name: '手机档仍显示正文拖拽边'});
  if (inner && chatW && inner.getBoundingClientRect().width < chatW - 1)
    off.push({'name': '输入条比正文列还窄（拖宽后对不齐）', 'inner': Math.round(inner.getBoundingClientRect().width), 'chatW': Math.round(chatW)});
  const doc = document.documentElement;
  if (doc.scrollWidth > W + 2) off.push({name: '整页横向溢出', over: doc.scrollWidth - W});
  return {off, W, H, chatW: Math.round(chatW), gut: [gutDisp(gl), gutDisp(gr)],
          rail: document.body.classList.contains('side-rail')};
}"""

MATPROBE = r"""() => {
  const p = document.querySelector('#matPanel');
  const W = innerWidth, H = innerHeight;
  if (!p || !p.classList.contains('show')) return {open: false};
  const r = p.getBoundingClientRect();
  const parts = ['#mtDrop', '#mtText', '#mtAddText'].filter(s => !document.querySelector(s));
  const body = p.querySelector('.mt-body');
  const scrollable = (el) => {
    const cs = getComputedStyle(el);
    return (cs.overflowY === 'auto' || cs.overflowY === 'scroll') && el.scrollHeight > el.clientHeight + 2
      || (cs.overflowX === 'auto' || cs.overflowX === 'scroll') && el.scrollWidth > el.clientWidth + 2;
  };
  const reachable = (el) => {
    for (let a = el.parentElement; a && a !== document.body; a = a.parentElement) {
      if (scrollable(a)) return true;
    }
    return false;
  };
  const over = [...p.querySelectorAll('*')].filter(e => {
    const b = e.getBoundingClientRect();
    if (!b.width && !b.height) return false;
    // 面板内容区自己可滚动时，位于视口外的按钮属于「可滚动到达」，不是被裁死。
    if (reachable(e)) return false;
    return b.right > W + 2 || b.left < -2 || b.bottom > H + 2;
  }).length;
  return {open: true, left: Math.round(r.left), right: Math.round(r.right),
          top: Math.round(r.top), bottom: Math.round(r.bottom),
          w: Math.round(r.width), h: Math.round(r.bottom - r.top),
          over, missing: parts,
          canScroll: body ? ['auto', 'scroll'].includes(getComputedStyle(body).overflowY) : false,
          items: p.querySelectorAll('.mt-item').length};
}"""


def run(a):
    profiles = PROFILES if not a.profiles else [
        (int(p.split('x')[0]), int(p.split('x')[1]), '自定义') for p in a.profiles.split(',')]
    if a.quick:
        profiles = [p for p in PROFILES if f'{p[0]}x{p[1]}' in QUICK]
    pages = PAGES if not a.pages else [p for p in PAGES if p[0] in a.pages.split(',')]
    os.makedirs(OUT, exist_ok=True)
    report, fails = {}, []

    def bad(key, why, extra=None):
        fails.append({'at': key, 'why': why, 'extra': extra})

    with sync_playwright() as p:
        # 本机不一定是 Linux：按顺序找一个能用的 Chrome（KB_CHROMIUM 可显式指定）。
        # Playwright 缓存目录的版本号随 playwright 升级而变化（1208 → 1259 …），
        # 不能写死；在 ms-playwright 下按 glob 找当前安装的 headless shell。
        _pw_shell = next((g for g in glob.glob(os.path.join(
            os.path.expanduser('~'), 'Library/Caches/ms-playwright',
            'chromium_headless_shell-*', '*', 'chrome-headless-shell')) if os.path.exists(g)), '')
        exe = next((c for c in (
            os.environ.get('KB_CHROMIUM'),
            '/usr/bin/chromium',
            '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
            _pw_shell,
        ) if c and os.path.exists(c)), '/usr/bin/chromium')
        gpu = os.environ.get('KB_AUDIT_GPU') == '1'
        launch_args = ['--no-sandbox', '--disable-dev-shm-usage']
        if not gpu:
            launch_args += ['--disable-gpu', '--disable-gpu-compositing',
                            '--disable-accelerated-2d-canvas',
                            '--disable-features=CanvasOopRasterization']
        b = p.chromium.launch(executable_path=exe, args=launch_args)
        for w, h, label in profiles:
            tag = f'{w}x{h}'
            ctx = b.new_context(viewport={'width': w, 'height': h},
                                reduced_motion='reduce') if not gpu else b.new_context(viewport={'width': w, 'height': h})
            pg = ctx.new_page()
            if not gpu:
                pg.add_init_script(AUDIT_QUIET_JS)
            errors = []
            pg.on('console', lambda m: errors.append(m.text[:160]) if m.type == 'error' else None)
            pg.on('pageerror', lambda e: errors.append('PAGEERROR ' + str(e)[:150]))
            # 2026-12-12：主站默认落地改成 /agent（一个对话窗口），不带 page 参数会被 JS 跳走，
            # 所以巡检统一从 ?page=dash 进主站；特殊独立页（agent/nebula/nexus）各自 goto。
            pg.goto(URL + '?page=dash', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(2600)
            rec = {'label': label, 'pages': {}}
            for key, name in pages:
                try:
                    if key == 'agent':
                        # P2-T2：/agent 已并入主站统一外壳，交互在 /agent?embed=1 的 iframe 内。
                        # 主站只负责外壳、菜单、顶栏；iframe 内是对话区 + 页内会话历史栏。
                        pg.goto(URL + '?page=agent', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(2800)
                        fr = None
                        for _ in range(20):
                            # 0.1.0 合并后智能写作统一挂在 /writing（/agent 只做兼容跳转）；
                            # 旧巡检只认 /agent，会让 iframe 永远找不到并跌进已废弃的交互代码。
                            fr = pg.frame(url=lambda u: ('/writing' in u or '/agent' in u) and 'embed=1' in u)
                            if fr:
                                break
                            pg.wait_for_timeout(300)
                        if not fr:
                            raise RuntimeError('智能写作 iframe 没有加载')
                        shell = pg.evaluate("""() => ({
                          view: (document.querySelector('.view.active') || {}).id || '',
                          body: document.body.className,
                          title: (document.querySelector('#pageTitle') || {}).textContent || '',
                          groups: [...document.querySelectorAll('.side .nav-group')]
                                  .filter(e => getComputedStyle(e).display !== 'none').length,
                          items: [...document.querySelectorAll('.side .nav-item')]
                                  .filter(e => getComputedStyle(e).display !== 'none').length,
                          frame: !!document.querySelector('#agentFrame')
                        })""")
                        pr = fr.evaluate(AGENTPROBE)
                        pr['shell'] = shell
                        pg.screenshot(path=f'{OUT}/{tag}_{key}.png')
                        if shell['view'] != 'v-agent' or not shell['frame']:
                            pr.setdefault('off', []).append({'name': '主站没落到智能写作视图', **shell})
                        if not shell['frame']:
                            pr.setdefault('off', []).append({'name': '主站没有智能写作 iframe'})
                        if shell['title'] != '智能写作':
                            pr.setdefault('off', []).append({'name': '主站顶栏标题不是智能写作', 'title': shell['title']})
                        # 素材面板
                        try:
                            fr.evaluate("()=>{const b=document.querySelector('#matBtn'); if(b) b.click();}")
                            pg.wait_for_timeout(700)
                            pg.screenshot(path=f'{OUT}/{tag}_{key}_mat.png')
                            pr['mat'] = fr.evaluate(MATPROBE)
                            fr.evaluate("()=>{const x=document.querySelector('#matPanel .sk-x'); if(x) x.click();}")
                            pg.wait_for_timeout(250)
                        except Exception as e:
                            pr['mat'] = {'open': False, 'err': str(e)[:80]}
                        # 会话历史栏：桌面常驻（页内历史栏），手机走抽屉；新对话入口必须可达
                        try:
                            # 主站侧栏会占掉宽度：1024 外宽时 iframe 内宽只有约 898，
                            # 嵌入页按内宽走手机抽屉。判断必须用 iframe 的 innerWidth。
                            embed_w = fr.evaluate("()=>innerWidth")
                            if embed_w > 900:
                                s0 = fr.evaluate("""()=>({sw:Math.round(document.querySelector('#side').getBoundingClientRect().width),
                                  disp:getComputedStyle(document.querySelector('#side')).display,
                                  top:getComputedStyle(document.querySelector('#top')).display,
                                  head:getComputedStyle(document.querySelector('#side .side-head')).display,
                                  foot:getComputedStyle(document.querySelector('#side .side-foot')).display})""")
                                fr.click('#newBtn'); pg.wait_for_timeout(350)
                                s1 = fr.evaluate("()=>({title:document.querySelector('#topTitle').textContent, msgs:document.querySelector('#msgs').children.length, input:!!document.querySelector('#input')})")
                                pr['side'] = {'desktop': s0, 'newChat': s1}
                                if s0['disp'] == 'none' or s0['sw'] < 200:
                                    pr.setdefault('off', []).append({'name': '桌面会话历史栏没显示', **s0})
                                if s0['top'] != 'none':
                                    pr.setdefault('off', []).append({'name': '嵌入页还显示了自己的旧顶栏', 'top': s0['top']})
                                if s0['head'] != 'none' or s0['foot'] != 'none':
                                    pr.setdefault('off', []).append({'name': '嵌入页仍显示自己的品牌/页脚入口', **s0})
                                if s1['title'] != '新对话' or s1['msgs'] != 0 or not s1['input']:
                                    pr.setdefault('off', []).append({'name': '新对话按钮没生效', **s1})
                            else:
                                fr.click('#menuBtn'); pg.wait_for_timeout(500)
                                d1 = fr.evaluate("""()=>{const s=document.querySelector('#side');return {on:s.classList.contains('on'),
                                  left:Math.round(s.getBoundingClientRect().left),mask:document.querySelector('#mask').classList.contains('on')}}""")
                                pg.screenshot(path=f'{OUT}/{tag}_{key}_side_drawer.png')
                                fr.click('#sideClose'); pg.wait_for_timeout(350)
                                d2 = fr.evaluate("()=>document.querySelector('#side').classList.contains('on')")
                                top = fr.evaluate("""()=>({h:Math.round(document.querySelector('#top').getBoundingClientRect().height),
                                  menu:getComputedStyle(document.querySelector('#menuBtn')).display,
                                  newBtn:getComputedStyle(document.querySelector('#topNewBtn')).display,
                                  label:getComputedStyle(document.querySelector('#menuBtn'),'::after').content})""")
                                pr['side'] = {'drawer': d1, 'closed': (not d2), 'topbar': top}
                                if not d1['on'] or d1['left'] < -1 or not d1['mask']:
                                    pr.setdefault('off', []).append({'name': '手机「最近对话」拉不出会话抽屉', **d1})
                                if d2:
                                    pr.setdefault('off', []).append({'name': '手机会话抽屉关不上'})
                                if top['menu'] == 'none' or top['newBtn'] == 'none':
                                    pr.setdefault('off', []).append({'name': '手机页内顶栏缺「最近对话 / 新对话」入口', **top})
                                if '最近对话' not in (top.get('label') or ''):
                                    pr.setdefault('off', []).append({'name': '手机「最近对话」按钮没有文字', **top})
                                fr.click('#topNewBtn'); pg.wait_for_timeout(350)
                                nc = fr.evaluate("()=>({title:document.querySelector('#topTitle').textContent, msgs:document.querySelector('#msgs').children.length})")
                                pr['side']['newChat'] = nc
                                if nc['title'] != '新对话' or nc['msgs'] != 0:
                                    pr.setdefault('off', []).append({'name': '手机新对话按钮没生效', **nc})
                        except Exception as e:
                            pr.setdefault('off', []).append({'name': '会话历史栏测量失败', 'err': str(e)[:80]})
                        rec['pages'][key] = pr
                        why = [o.get('name') for o in pr['off']]
                        m = pr.get('mat') or {}
                        if not m.get('open'):
                            why.append('素材面板打不开')
                        else:
                            if m.get('right', 0) > pr['W'] + 2 or m.get('left', 0) < -2:
                                why.append(f"素材面板横向出屏 {m.get('left')}~{m.get('right')}")
                            if m.get('bottom', 0) > pr['H'] + 2 or m.get('top', 0) < -2:
                                why.append(f"素材面板纵向出屏 {m.get('top')}~{m.get('bottom')}")
                            if m.get('over'):
                                why.append(f"面板里 {m['over']} 个元素出屏")
                            if m.get('missing'):
                                why.append('面板缺件 ' + ','.join(m['missing']))
                        if why:
                            bad(f'{tag}/{key}', '；'.join(why), pr)
                            print(f'{tag:>9} {key:<9} FAIL {"；".join(why)}', flush=True)
                        else:
                            print(f"{tag:>9} {key:<9} ok 外壳菜单{shell['groups']}组/{shell['items']}项 素材面板{m.get('w')}x{m.get('h')} 可滚={m.get('canScroll')}", flush=True)
                        pg.goto(URL + '?page=dash', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(1600)
                        continue
                    if key == 'graph':
                        # 图谱页是独立页（/nebula 平面图），不进 SPA；单独开页测
                        pg.goto(URL + 'nebula', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(2600)
                        pg.screenshot(path=f'{OUT}/{tag}_{key}.png')
                        pr = pg.evaluate(MAPPROBE)
                        # 星云外的两个视图（层级/关系）也要查：它们和画布共用一页，
                        # 以前只测默认视图，切过去溢出没人发现。
                        for v, vn in (('tree', '层级'), ('rel', '关系')):
                            try:
                                pg.click(f'#vsw button[data-v="{v}"]', timeout=5000)
                                pg.wait_for_timeout(1600)
                                pg.screenshot(path=f'{OUT}/{tag}_graph_{v}.png')
                                vr = pg.evaluate(GRAPHCHECK)
                                rec['pages'][key + '_' + v] = vr
                                if vr['docOverflow'] > 1 or vr['off'] or (v == 'tree' and vr['rows'] < 2):
                                    bad(f'{tag}/graph_{v}', f'{vn}视图越界/缺行',
                                        vr['off'][:3] or [vr['docOverflow'], vr['rows']])
                                    print(f'{tag:>9} graph_{v:<4} FAIL overflow={vr["docOverflow"]} rows={vr["rows"]}', flush=True)
                                else:
                                    print(f'{tag:>9} graph_{v:<4} ok rows={vr["rows"]}', flush=True)
                            except Exception as e:
                                bad(f'{tag}/graph_{v}', '切视图失败', str(e)[:80])
                                print(f'{tag:>9} graph_{v:<4} FAIL {str(e)[:60]}', flush=True)
                        pg.goto(URL + '?page=dash', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(1600)
                        rec['pages'][key] = pr
                        if pr['docOverflow'] > 1 or pr['off']:
                            bad(f'{tag}/{key}', '越界/缺件', pr['off'][:4] or [pr['docOverflow']])
                            print(f'{tag:>9} {key:<9} FAIL overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                        else:
                            print(f'{tag:>9} {key:<9} ok', flush=True)
                        continue
                    if key == 'nexus':
                        # 独立页：三视图逐个量（首页默认 = 星云），再单独量详细页
                        pg.goto(URL + 'nebula/nexus', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(3200)
                        pr = {'views': {}, 'detail': {}}
                        for v in ('overview', 'cascade', 'web'):
                            if v != 'overview':
                                pg.evaluate(f"document.querySelector('.tab[data-v=\"{v}\"]').click()")
                                if v == 'web':
                                    # 星链视图要现算每一条边：冷启动/刚重启时固定等 2.4 秒不够，
                                    # 2026-12-12 实测冒过一次「web 只画出 1 张卡」的假 FAIL
                                    # （同一页面单独复跑、全量复跑都是 ok）。改成等它画够 8 个节点
                                    # （最多 10 秒），真画不出来照样判 FAIL —— 放宽的是等待，不是门槛。
                                    for _ in range(20):
                                        if pg.evaluate(
                                                "document.querySelectorAll('#nodes .n').length") >= 8:
                                            break
                                        pg.wait_for_timeout(500)
                                else:
                                    pg.wait_for_timeout(1800)
                            pg.screenshot(path=f'{OUT}/{tag}_{key}_{v}.png')
                            pr['views'][v] = pg.evaluate(GEOM)
                        # 详细页：回层级星链，点第一张文档卡
                        pg.evaluate("document.querySelector('.tab[data-v=\"cascade\"]').click()")
                        pg.wait_for_timeout(1800)
                        pg.evaluate("() => { const d = document.querySelectorAll('#nodes .n.doc')[0]; if (d) d.click(); }")
                        pg.wait_for_timeout(3200)
                        pg.screenshot(path=f'{OUT}/{tag}_{key}_detail.png')
                        pr['detail'] = pg.evaluate(DETAIL)
                        rec['pages'][key] = pr
                        why = []
                        for v in ('overview', 'cascade', 'web'):
                            g = pr['views'][v]
                            if g['nodes'] < 8:
                                why.append(f"{v} 只画出 {g['nodes']} 张卡")
                            if g['offY']:
                                why.append(f"{v} 有 {g['offY']} 张卡上下越界")
                            if g['over']:
                                why.append(f"{v} 有 {g['over']} 处卡片互相压住")
                            if g['offL']:
                                why.append(f"{v} 左侧出屏 {g['offL'][:2]}")
                            if g['banner']:
                                why.append(f'{v} 挂了报错横幅')
                            if g['scrollable'] > 2 and not g['canScroll']:
                                why.append(f"{v} 横向滑不动（比屏宽 {g['scrollable']}px）")
                            if g['scrollable'] <= 2 and (g['rightMost'] > g['W'] + 2 or g['offR']):
                                why.append(f"{v} 顶出右边界 {g['offR'][:2] or g['rightMost'] - g['W']}")
                        d = pr['detail']
                        if not d.get('open'):
                            why.append('详细页没打开')
                        else:
                            if d['secs'] < 2:
                                why.append(f"详细页只有 {d['secs']} 个分区（关联性没出来）")
                            if d['rels'] < 3:
                                why.append(f"详细页只有 {d['rels']} 条可点的关联文档")
                            if d['wide']:
                                why.append(f"详细页有 {d['wide']} 个元素横向溢出")
                            if d['left'] < -1 or d['right'] > d['W'] + 1:
                                why.append(f"详细页出屏 {d['left']}~{d['right']}")
                        if why:
                            bad(f'{tag}/{key}', '；'.join(why), pr)
                            print(f"{tag:>9} {key:<9} FAIL {'；'.join(why)}", flush=True)
                        else:
                            ov = pr['views']['overview']
                            print(f"{tag:>9} {key:<9} ok 首页{ov['nodes']}卡 星链{pr['views']['cascade']['nodes']}卡 "
                                  f"详细页{d['secs']}区/{d['rels']}关联", flush=True)
                        pg.goto(URL + '?page=dash', wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(1500)
                        continue
                    pg.evaluate(f"()=>go('{key}')")
                    if key == 'nebula':
                        # /api/stats 在图谱首屏较慢（10s 上下），固定等 5s 会把
                        # “还在加载”误判成“实时数据没接入”。等到真实数据到位再测。
                        for _ in range(30):
                            ready = pg.evaluate(
                                """() => { const f=document.getElementById('nebulaFrame');
                                  const w=f && f.contentWindow; const u=w && w.__KHUniverse;
                                  let st=null; try { st=u && u.liveStats ? u.liveStats() : null; } catch (e) {}
                                  return !!(u && st && st.docs && st.nodes && st.edges); }"""
                            )
                            if ready:
                                break
                            pg.wait_for_timeout(700)
                        pg.wait_for_timeout(700)
                    else:
                        pg.wait_for_timeout(1800)
                    pg.screenshot(path=f'{OUT}/{tag}_{key}.png')
                    pr = pg.evaluate(PROBE)
                except Exception as e:
                    pr = {'off': [{'err': str(e)[:80]}], 'docOverflow': -1, 'vOverflow': -1}
                rec['pages'][key] = pr
                if key == 'nebula':
                    # 用户要求「无论什么情况左侧菜单都不能消失」：这一页是 iframe 嵌的云图，
                    # 必须确认 ①外层 iframe 真铺开了 ②左侧菜单还在（不是被整页跳走）
                    nb = pg.evaluate("""() => {
                        const f = document.getElementById('nebulaFrame');
                        const w = f ? f.contentWindow : null;
                        const u = w && w.__KHUniverse;
                        const st = u && u.liveStats ? u.liveStats() : null;
                        const sg = w ? w.document.getElementById('stage') : null;
                        const mb = w ? w.document.getElementById('mobile-universe') : null;
                        const mg = u && u.mobileGraph ? u.mobileGraph() : null;
                        let ds = null;
                        try { ds = u && u.docStats ? u.docStats() : null; } catch (e) {}
                        let rl = null;
                        try { rl = u && u.rel ? u.rel() : null; } catch (e) {}
                        const s = document.querySelector('.side');
                        return {frame: !!f, w: f ? f.clientWidth : 0, h: f ? f.clientHeight : 0,
                                side: s ? getComputedStyle(s).display : 'none',
                                src: f ? f.getAttribute('src') || '' : '',
                                universe: !!u,
                                live: !!(st && st.docs && st.nodes && st.edges),
                                rel: rl,
                                docs: st ? st.docs : 0, nodes: st ? st.nodes : 0,
                                edges: st ? st.edges : 0,
                                docStats: ds,
                                metrics: w ? (w.KH_METRICS || {}) : {},
                                innerW: w ? w.innerWidth : 0,
                                stage: sg ? getComputedStyle(sg).display : 'none',
                                mobile: mb ? getComputedStyle(mb).display : 'none',
                                mobileGraph: mg,
                                stageBox: sg ? (() => { const r = sg.getBoundingClientRect();
                                    return {w: Math.round(r.width), h: Math.round(r.height)}; })() : null};
                    }""")
                    rec['nebulaFrame'] = nb
                    if not nb['frame'] or nb['w'] <= 0 or nb['h'] < 200 or nb['side'] == 'none':
                        bad(f'{tag}/nebula', '云图 iframe 未铺开或左侧菜单消失', nb)
                        print(f'{tag:>9} nebula    FAIL frame={nb}', flush=True)
                    elif not nb.get('universe') or not nb.get('live'):
                        bad(f'{tag}/nebula', '知识星图未就绪或实时数据未加载', nb)
                        print(f'{tag:>9} nebula    FAIL universe={nb.get("universe")} live={nb.get("live")}', flush=True)
                    elif not (nb.get('rel') and nb['rel'].get('loaded') and
                              nb['rel'].get('nodes', 0) > 0 and nb['rel'].get('links', 0) > 0):
                        bad(f'{tag}/nebula', '关系图谱未加载或没有真实节点/关系', nb.get('rel'))
                        print(f'{tag:>9} nebula    FAIL rel={nb.get("rel")}', flush=True)
                    elif nb.get('innerW', 0) <= 900 and (
                            nb.get('mobile') == 'none' or not nb.get('mobileGraph') or
                            not nb['mobileGraph'].get('shown') or
                            nb['mobileGraph'].get('w', 0) < 150 or
                            nb['mobileGraph'].get('h', 0) < 150 or
                            nb['mobileGraph'].get('drawn', 0) < 1):
                        bad(f'{tag}/nebula', '窄屏星图未显示', nb)
                        print(f'{tag:>9} nebula    FAIL mobile={nb.get("mobile")} '
                              f'graph={nb.get("mobileGraph")}', flush=True)
                    elif nb.get('innerW', 0) > 900 and nb.get('stage') == 'none':
                        bad(f'{tag}/nebula', '宽屏星图舞台未显示', nb)
                        print(f'{tag:>9} nebula    FAIL stage={nb.get("stage")}', flush=True)
                    if nb.get('innerW', 0) <= 900 and nb.get('mobileGraph', {}).get('shown'):
                        if nb['mobileGraph'].get('labels', 0) < 1:
                            bad(f'{tag}/nebula', '窄屏星图没有文字标签', nb.get('mobileGraph'))
                            print(f'{tag:>9} nebula    FAIL mobile labels={nb["mobileGraph"].get("labels")}',
                                  flush=True)
                        tabs = pg.evaluate(MOBILE_TABS)
                        nb['mobileTabs'] = tabs
                        rec['nebulaFrame'] = nb
                        for mk in ('focus', 'library'):
                            mt = (tabs or {}).get(mk) or {}
                            if mt.get('view') != mk or mt.get('labels', 0) < 1 or not mt.get('labelText'):
                                bad(f'{tag}/nebula', f'窄屏星图 {mk} 没有文字标签', tabs)
                                print(f'{tag:>9} nebula    FAIL mobile {mk} labels={mt}', flush=True)
                if pr['docOverflow'] > 1 or pr['off']:
                    bad(f'{tag}/{key}', '越界/硬裁', pr['off'][:3] or [pr['docOverflow']])
                    print(f'{tag:>9} {key:<9} FAIL overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                else:
                    print(f'{tag:>9} {key:<9} ok', flush=True)

                if key != 'agent':
                    continue
                # ---- 问答页交互态 ----
                ux = pg.evaluate(UX)
                rec['agentUX'] = ux
                narrow = w <= 1100
                if not ux['chat'] or ux['chat']['h'] < 110:
                    bad(f'{tag}/agent', '对话区被压得看不见（<110px）', ux['chat'])
                for nm, box in (('附件按钮', ux['attach']), ('提问按钮', ux['send']), ('输入框', ux['q'])):
                    if not box or not box['shown'] or not box['inX'] or box['w'] < 24:
                        bad(f'{tag}/agent', f'{nm}看不见/越界', box)
                if ux['chipLines'] > 1 and ux['filterOverflowX'] <= 0:
                    bad(f'{tag}/agent', f'检索范围折行({ux["chipLines"]} 行)且不能横滑', ux)
                if narrow:
                    for nm, box in ux['drawerBtns'].items():
                        if not box or not box['shown'] or not box['inX']:
                            bad(f'{tag}/agent', f'抽屉入口 {nm} 不可见', box)
                    for which, pid in (('right', 'agent-right'), ('side', 'agent-side')):
                        pg.evaluate(f"()=>toggleAgentPanel('{which}')")
                        pg.wait_for_timeout(700)
                        pg.screenshot(path=f'{OUT}/{tag}_{pid}.png')
                        d = pg.evaluate("""()=>{
                          const dr=document.querySelector('.agent-right.open,.agent-side.open');
                          const back=document.querySelector('.agent-right.open>.ap-hd .ap-close,.agent-side.open .ap-close');
                          const ft=dr?dr.querySelector('.ap-ft'):null;
                          const rb=back?back.getBoundingClientRect():null, rf=ft?ft.getBoundingClientRect():null;
                          return {open:!!dr,
                            back:rb?{top:Math.round(rb.top),bottom:Math.round(rb.bottom),right:Math.round(rb.right),w:Math.round(rb.width)}:null,
                            ft:rf?{top:Math.round(rf.top),bottom:Math.round(rf.bottom)}:null,
                            vh:innerHeight, vw:innerWidth};}""")
                        rec.setdefault('drawers', {})[f'{tag}/{pid}'] = d
                        if not d['open']:
                            bad(f'{tag}/{pid}', '抽屉没打开')
                        if not d['back'] or d['back']['top'] < -1 or d['back']['right'] > w + 1 or d['back']['w'] < 40:
                            bad(f'{tag}/{pid}', '顶栏返回不可见/太小', d['back'])
                        if not d['ft'] or d['ft']['bottom'] > h + 1:
                            bad(f'{tag}/{pid}', '底栏返回不在屏内', d['ft'])
                        pg.evaluate("()=>closeAgentPanels()")
                        pg.wait_for_timeout(300)
                # 弹窗可用性（每个档位都验）
                pg.evaluate("()=>openModal('巡检弹窗','内容占位',[{t:'确定',cls:'primary',fn:function(){closeModal()}}])")
                pg.wait_for_timeout(500)
                pg.screenshot(path=f'{OUT}/{tag}_modal.png')
                md = pg.evaluate("""()=>{const m=document.querySelector('.modal'),ft=document.getElementById('modalFt'),
                    x=document.querySelector('.modal-hd button');
                  const r=m.getBoundingClientRect(),rf=ft.getBoundingClientRect(),rx=x.getBoundingClientRect();
                  return {inView:r.top>=-1&&r.bottom<=innerHeight+1&&r.left>=-1&&r.right<=innerWidth+1,
                          ftIn:rf.bottom<=innerHeight+1, closeIn:rx.top>=-1&&rx.right<=innerWidth+1,
                          w:Math.round(r.width),h:Math.round(r.height)};}""")
                rec.setdefault('modal', {})[tag] = md
                if not (md['inView'] and md['ftIn'] and md['closeIn']):
                    bad(f'{tag}/modal', '弹窗超出屏幕/关闭按钮不可见', md)
                pg.evaluate("()=>closeModal()")
                pg.wait_for_timeout(300)
                # 标签切换保留对话
                pg.evaluate("""()=>{AGENT.messages=[{role:'user',text:'巡检消息A'},{role:'ai',answer:'巡检回答A',confidence:88,evidence:[],elapsed_ms:1}];renderAgentChat();}""")
                pg.wait_for_timeout(250)
                pg.evaluate("()=>setAgentMode('materials',document.querySelector('[data-amode=materials]'))")
                pg.wait_for_timeout(350)
                pg.evaluate("()=>setAgentMode('answer',document.querySelector('[data-amode=answer]'))")
                pg.wait_for_timeout(350)
                kept = pg.evaluate("()=>document.getElementById('agentChat').textContent.indexOf('巡检消息A')>=0")
                rec.setdefault('tabsKeep', {})[tag] = kept
                if not kept:
                    bad(f'{tag}/agent', '切换标签后对话丢失')
                # 返回键：关层不关页面
                pg.evaluate("()=>toggleAgentPanel('right')")
                pg.wait_for_timeout(400)
                pg.go_back()
                pg.wait_for_timeout(700)
                alive = pg.evaluate("()=>!document.querySelector('.agent-right.open')&&!!document.getElementById('agentQ')&&!!document.querySelector('.view.active')")
                rec.setdefault('backKey', {})[tag] = alive
                if not alive:
                    bad(f'{tag}/agent', '返回键把页面退掉了/抽屉没关')
                # 复位对话内容
                pg.evaluate("()=>{AGENT.messages=[];AGENT.threads={};renderAgentChat();}")
            rec['consoleErrors'] = errors
            if errors:
                bad(tag, f'{len(errors)} 条 console 报错', errors[:3])
            report[tag] = rec
            pg.close()
            ctx.close()

    with open(os.path.join(OUT, 'audit.json'), 'w', encoding='utf-8') as f:
        json.dump({'profiles': [f'{w}x{h}' for w, h, _ in profiles], 'fails': fails, 'report': report},
                  f, ensure_ascii=False, indent=1)
    print(f'\n== FAIL: {len(fails)} ==')
    for x in fails[:40]:
        print(f'  {x["at"]:<22} {x["why"]}  {str(x["extra"])[:150]}')
    return 1 if fails else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--profiles', default='')
    ap.add_argument('--pages', default='')
    ap.add_argument('--quick', action='store_true')
    sys.exit(run(ap.parse_args()))
