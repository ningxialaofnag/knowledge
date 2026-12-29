#!/usr/bin/env python3
"""UI 多场景适配巡检：每个页面 × 每个视口，出一张图 + 结构化越界清单。
用法: venv/bin/python tools/ui/matrix.py [--widths 360,390,768,1024,1440] [--pages dash,agent,...]
可用 KB_WEB_BASE 指向隔离 dev（默认 http://127.0.0.1:8765）。
输出: docs/shots/ui-matrix/<width>_<page>.png 与 matrix.json
"""
import os, sys, json, argparse, glob
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
WEB_BASE = os.environ.get('KB_WEB_BASE', 'http://127.0.0.1:8765').rstrip('/')
OUT = os.path.join(BASE, 'docs/shots/ui-matrix')
# 2026-12-21 合并后的菜单：工作台/知识/管理共八项；旧 extlib/conv/graph 已下线，
# 知识图谱统一为 nebula（走主站 iframe）。
PAGES = [('dash','知识概览'),('agent','智能写作'),('upload','上传文章'),('docs','文档管理'),
         ('wiki','Wiki知识'),('nebula','知识图谱'),('eval','评估优化'),('settings','系统设置')]
# 当前所有页面都从主站 go() 进入；保留空表以兼容下面的旧分支结构。
DEEPLINK = {}
PROBE = """() => {
  const W = window.innerWidth, out = [];
  const root = document.querySelector('.view.active');
  if(!root) return {off:[],docOverflow:0};
  for (const el of root.querySelectorAll('*')) {
    const s = getComputedStyle(el);
    if (s.display==='none'||s.visibility==='hidden'||parseFloat(s.opacity)===0) continue;
    const r = el.getBoundingClientRect();
    if (r.width<2||r.height<2) continue;
    if (el.closest('.gsearch-drop')) continue;
    if (el.closest('.gdetail:not(.show), .modal-mask:not(.show), .side:not(.open), .agent-side:not(.open), .agent-right:not(.open)')) continue;  // 抽屉/弹窗未展开
    let bad = r.right > W+1.5 || r.left < -1.5;
    if (!bad && el.scrollWidth > el.clientWidth+2 && s.overflowX==='hidden'
        && s.textOverflow!=='ellipsis' && el.children.length===0) bad = true;  // 硬裁且无省略号
    if (!bad) continue;
    let p = el.parentElement, scrollOK = false;
    while (p) { const ps = getComputedStyle(p);
      if ((ps.overflowX==='auto'||ps.overflowX==='scroll') && p.scrollWidth > p.clientWidth+2) { scrollOK = true; break; }
      p = p.parentElement; }
    if (scrollOK) continue;
    out.push({tag: el.tagName.toLowerCase(), cls: (el.className||'').toString().slice(0,44),
              right: Math.round(r.right), left: Math.round(r.left), w: Math.round(r.width),
              txt: (el.textContent||'').trim().slice(0,26)});
  }
  return {off: out.slice(0,20), docOverflow: document.documentElement.scrollWidth - window.innerWidth};
}"""

# 智能写作已嵌入主站外壳：iframe 自己也是独立视口，必须单独量它的溢出与页内入口。
EMBED_PROBE = """() => {
  const W=innerWidth,H=innerHeight,off=[];
  const box = s => { const e=document.querySelector(s); if(!e) return null; const r=e.getBoundingClientRect();
    return {disp:getComputedStyle(e).display,w:r.width,h:r.height,l:r.left,r:r.right,t:r.top,b:r.bottom}; };
  for (const [name,sel] of [['输入框','#input'],['发送按钮','#sendBtn'],['输入条','#composer']]) {
    const b=box(sel); if(!b || b.disp==='none' || b.w<2) off.push({name:name+'不可见'});
    else if (b.r>W+1 || b.l<-1 || b.b>H+1) off.push({name:name+'出屏',l:Math.round(b.l),r:Math.round(b.r),b:Math.round(b.b)});
  }
  const side=document.querySelector('#side'), sideOn=!!(side&&side.classList.contains('on'));
  if (W>900) {
    const b=box('#side'); if(!b || b.disp==='none' || b.w<200) off.push({name:'桌面会话历史栏没显示',w:b&&Math.round(b.w)});
    if ((box('#side .side-head')||{}).disp !== 'none') off.push({name:'桌面还露着嵌入页品牌头'});
    if ((box('#top')||{}).disp !== 'none') off.push({name:'桌面还露着嵌入页旧顶栏'});
  } else {
    if (sideOn) {
      const b=box('#side'); if(!b || b.l < -1 || b.w<200 || b.r>W+1) off.push({name:'手机会话抽屉出屏',l:b&&Math.round(b.l),w:b&&Math.round(b.w)});
    } else {
      for (const [name,sel] of [['最近对话','#menuBtn'],['新对话','#topNewBtn']]) {
        const b=box(sel); if(!b || b.disp==='none' || b.w<2) off.push({name:'手机缺'+name+'入口'});
        else if (b.r>W+1||b.l<-1||b.b>H+1) off.push({name:'手机'+name+'出屏',l:Math.round(b.l),r:Math.round(b.r)});
      }
    }
  }
  return {off, docOverflow:document.documentElement.scrollWidth-W, W, H, sideOn,
          embed:document.documentElement.classList.contains('embed')};
}"""

def _chromium():
    """本机不一定是 Linux：按顺序找一个能用的 Chrome（KB_CHROMIUM 可显式指定）。

    NAS 上 /usr/bin/chromium 就在那儿；macOS 上没有这个路径，以前直接写死它会
    「executable doesn't exist at /usr/bin/chromium」，整个巡检一步都跑不了。
    """
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        next((g for g in glob.glob(os.path.join(
            os.path.expanduser('~'), 'Library/Caches/ms-playwright',
            'chromium_headless_shell-*', '*', 'chrome-headless-shell')) if os.path.exists(g)), ''),
    ]
    return next((c for c in cands if c and os.path.exists(c)), '/usr/bin/chromium')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--widths', default='360,390,768,1024,1440')
    ap.add_argument('--pages', default='')
    ap.add_argument('--height', type=int, default=0)
    a = ap.parse_args()
    widths = [int(x) for x in a.widths.split(',')]
    pages = PAGES if not a.pages else [p for p in PAGES if p[0] in a.pages.split(',')]
    os.makedirs(OUT, exist_ok=True)
    report = {}
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path=_chromium(), args=['--no-sandbox','--disable-dev-shm-usage'])
        for w in widths:
            h = a.height or (844 if w <= 430 else 1024 if w <= 820 else 900)
            pg = b.new_page(viewport={'width': w, 'height': h})
            pg.goto(WEB_BASE + '/?page=dash', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(3000)
            for key, name in pages:
                try:
                    if key in DEEPLINK:
                        # 独立页：测完必须回到 SPA 入口，否则下一轮的 go() 在新文档里不存在
                        pg.goto(WEB_BASE + DEEPLINK[key],
                                wait_until='domcontentloaded', timeout=90000)
                        pg.wait_for_timeout(3000)
                    else:
                        pg.evaluate(f"()=>go('{key}')")
                        pg.wait_for_timeout(2200)
                    shot = f'{OUT}/{w}_{key}.png'
                    pg.screenshot(path=shot)
                    probe = pg.evaluate(PROBE)
                except Exception as e:
                    probe = {'off': [{'err': str(e)[:80]}], 'docOverflow': -1}
                report[f'{w}/{key}'] = probe
                if key in DEEPLINK:
                    pg.goto(WEB_BASE + '/?page=dash',
                            wait_until='domcontentloaded', timeout=90000)
                    pg.wait_for_timeout(2000)
                flag = 'FAIL' if (probe['docOverflow'] > 1 or probe['off']) else 'ok'
                print(f'{w:>5} {key:<9} {flag:<4} overflow={probe["docOverflow"]} off={len(probe["off"])}', flush=True)
                if key == 'settings':
                    # 设置页现在是分页签（.set-tabs [data-set]）。默认只量到第一个页签，
                    # 不逐页签量的话新增的对话助手/渠道/流程/技能等页签等于没巡检过。
                    tabs = pg.evaluate(
                        "()=>[...document.querySelectorAll('.set-tabs [data-set]')].map(b=>b.dataset.set)"
                    )
                    if not tabs:
                        print('        (拿不到设置页签，跳过设置分节巡检)', flush=True)
                    for tab in tabs:
                        pg.evaluate(f"()=>setSettingsTab('{tab}')")
                        pg.wait_for_timeout(2200)
                        pr = pg.evaluate(PROBE)
                        report[f'{w}/settings:{tab}'] = pr
                        f2 = 'FAIL' if (pr['docOverflow'] > 1 or pr['off']) else 'ok'
                        print(f'{w:>5} set:{tab:<12} {f2:<4} overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                        if tab in ('agent_channels', 'agent_flow', 'agent_ext'):
                            pg.screenshot(path=f'{OUT}/{w}_settings_{tab}.png')
                if key == 'agent':
                    # 智能写作现在在主站外壳的 iframe 里：外壳和 iframe 各量一遍。
                    fr = None
                    for _ in range(30):
                        fr = pg.frame(url=lambda u: ('/writing' in u or '/agent' in u) and 'embed=1' in u)
                        if fr:
                            break
                        pg.wait_for_timeout(500)
                    if not fr:
                        report[f'{w}/agent-embed'] = {'off': [{'name': 'iframe 没加载'}], 'docOverflow': -1}
                        print(f'{w:>5} agent-embed FAIL iframe 没加载', flush=True)
                    else:
                        pg.wait_for_timeout(2500)
                        pr = fr.evaluate(EMBED_PROBE)
                        report[f'{w}/agent-embed'] = pr
                        f2 = 'FAIL' if (pr['docOverflow'] > 1 or pr['off'] or not pr['embed']) else 'ok'
                        print(f'{w:>5} agent-embed {f2:<4} overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                        if fr.evaluate("()=>innerWidth") <= 900:
                            fr.click('#menuBtn'); pg.wait_for_timeout(600)
                            pg.screenshot(path=f'{OUT}/{w}_agent-side.png')
                            pr = fr.evaluate(EMBED_PROBE)
                            report[f'{w}/agent-side'] = pr
                            f2 = 'FAIL' if (pr['docOverflow'] > 1 or pr['off']) else 'ok'
                            print(f'{w:>5} agent-side {f2:<4} overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                            fr.click('#sideClose'); pg.wait_for_timeout(300)
            pg.close()
        b.close()
    with open(os.path.join(OUT, 'matrix.json'), 'w', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    bad = {k: v for k, v in report.items() if v['docOverflow'] > 1 or v['off']}
    print(f'\n== 有问题的页面/视口: {len(bad)} ==')
    for k, v in bad.items():
        print(k, '→', v['off'][:3])

if __name__ == '__main__':
    main()
