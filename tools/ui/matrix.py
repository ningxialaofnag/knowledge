#!/usr/bin/env python3
"""UI 多场景适配巡检：每个页面 × 每个视口，出一张图 + 结构化越界清单。
用法: venv/bin/python tools/ui/matrix.py [--widths 360,390,768,1024,1440] [--pages dash,agent,...]
输出: docs/shots/ui-matrix/<width>_<page>.png 与 matrix.json
"""
import os, sys, json, argparse
from playwright.sync_api import sync_playwright

BASE = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
OUT = os.path.join(BASE, 'docs/shots/ui-matrix')
PAGES = [('dash','知识概览'),('agent','智能写作'),('search','语义检索'),('docs','文档管理'),
         ('wiki','Wiki知识库'),('graph','知识图谱'),('extlib','外部采集库'),('eval','评估与优化'),
         ('conv','对话记录'),('settings','系统设置')]
# 这两个页在原 SPA 里已经整页换掉（go() 走 location.replace），
# 必须直接打开独立地址，否则 go() 之后旧文档的抽屉函数是 undefined（2026-12-13 踩过）
DEEPLINK = {'agent': '/agent', 'graph': '/nebula'}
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

def _chromium():
    """本机不一定是 Linux：按顺序找一个能用的 Chrome（KB_CHROMIUM 可显式指定）。

    NAS 上 /usr/bin/chromium 就在那儿；macOS 上没有这个路径，以前直接写死它会
    「executable doesn't exist at /usr/bin/chromium」，整个巡检一步都跑不了。
    """
    cands = [
        os.environ.get('KB_CHROMIUM'),
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
        os.path.join(os.path.expanduser('~'), 'Library/Caches/ms-playwright',
                     'chromium_headless_shell-1208', 'chrome-headless-shell-mac-arm64',
                     'chrome-headless-shell'),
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
            pg.goto('http://127.0.0.1:8765/?page=dash', wait_until='domcontentloaded', timeout=90000)
            pg.wait_for_timeout(3000)
            for key, name in pages:
                try:
                    if key in DEEPLINK:
                        # 独立页：测完必须回到 SPA 入口，否则下一轮的 go() 在新文档里不存在
                        pg.goto('http://127.0.0.1:8765' + DEEPLINK[key],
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
                    pg.goto('http://127.0.0.1:8765/?page=dash',
                            wait_until='domcontentloaded', timeout=90000)
                    pg.wait_for_timeout(2000)
                flag = 'FAIL' if (probe['docOverflow'] > 1 or probe['off']) else 'ok'
                print(f'{w:>5} {key:<9} {flag:<4} overflow={probe["docOverflow"]} off={len(probe["off"])}', flush=True)
                if key == 'settings':
                    # 设置页 2026-12-13 改成「左侧分项 + 右侧一次一节」：默认只量了「通用设置」，
                    # 不逐节量的话另外十节（尤其采集设置）等于没巡检过。
                    secs = pg.evaluate("()=>{try{return Array.isArray(SET_SECS)?SET_SECS.map(s=>s[0]):[]}catch(e){return []}}")
                    if not secs:
                        print('        (拿不到 SET_SECS，跳过设置分节巡检)', flush=True)
                    for sec in secs:
                        pg.evaluate(f"()=>setSec('{sec}',1)")
                        pg.wait_for_timeout(650)
                        pr = pg.evaluate(PROBE)
                        report[f'{w}/settings:{sec}'] = pr
                        f2 = 'FAIL' if (pr['docOverflow'] > 1 or pr['off']) else 'ok'
                        print(f'{w:>5} set:{sec:<12} {f2:<4} overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                        if sec in ('collect', 'model', 'skills'):
                            pg.screenshot(path=f'{OUT}/{w}_settings_{sec}.png')
                if key == 'agent':
                    # 抽屉展开态也要过同一套越界判定（手机/平板上历史与资料走抽屉）
                    has_toggle = pg.evaluate("()=>typeof toggleAgentPanel==='function'")
                    if not has_toggle:
                        print('        (该页没有 toggleAgentPanel，跳过抽屉巡检)', flush=True)
                    for pid, fn in (() if not has_toggle else
                                    (('agent-side', 'toggleAgentPanel(\'side\')'),
                                     ('agent-right', 'toggleAgentPanel(\'right\')'))):
                        pg.evaluate(f"()=>{fn}")
                        pg.wait_for_timeout(700)
                        pg.screenshot(path=f'{OUT}/{w}_{pid}.png')
                        pr = pg.evaluate(PROBE)
                        report[f'{w}/{pid}'] = pr
                        f2 = 'FAIL' if (pr['docOverflow'] > 1 or pr['off']) else 'ok'
                        print(f'{w:>5} {pid:<9} {f2:<4} overflow={pr["docOverflow"]} off={len(pr["off"])}', flush=True)
                        pg.evaluate("()=>closeAgentPanels()")
                        pg.wait_for_timeout(250)
            pg.close()
        b.close()
    with open(os.path.join(OUT, 'matrix.json'), 'w') as f:
        json.dump(report, f, ensure_ascii=False, indent=1)
    bad = {k: v for k, v in report.items() if v['docOverflow'] > 1 or v['off']}
    print(f'\n== 有问题的页面/视口: {len(bad)} ==')
    for k, v in bad.items():
        print(k, '→', v['off'][:3])

if __name__ == '__main__':
    main()
